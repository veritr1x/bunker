// Simulator integration test for the native controller bridge. Unity's responder
// is represented by a Metal-backed view which records both simultaneous fingers.
#import "../../launcher/LunarPad.m"

static UIWindow *window;
static int back, skip, taps;
UIWindow *LTPadWindow(void) { return window; }
void LTPadBack(void) { back++; }
void LTPadToggle(void) {}
// The free camera (free_cam.c) is not flown in this test: the controller acts on the game as before.
static int freeCamToggles;
void free_cam_request_toggle(void) { freeCamToggles++; }
void free_cam_request_follow(FreeCamMode mode) { (void)mode; }
int external_follow_active(void) { return 0; }
void external_follow_request(void) {}
void external_follow_recenter(void) {}
unsigned reincomp_pad_native(unsigned buttons, float x, float y, float rx, float ry, unsigned flags, float *park) { (void)buttons; (void)x; (void)y; (void)rx; (void)ry; (void)flags; (void)park; return 0; }
void reincomp_pad_settings(const char *path) { (void)path; }
int external_follow_pad(float lx, float ly, float rx, float ry) { (void)lx; (void)ly; (void)rx; (void)ry; return 0; }
int free_cam_active(void) { return 0; }
void free_cam_pad(const float left[2], const float right[2], float sink, float rise, int fast, float seconds) {}
static int presses[PAD_BTN_COUNT], walkCalls, walkHeld;
static PadState gameState;
void bunker_pad_request(int button) {
    if (button == PAD_BTN_B) back++;
    if (button == PAD_BTN_Y) skip++;
    if (button > 0 && button < PAD_BTN_COUNT) presses[button]++;
}
void bunker_pad_state(PadState *out) { *out = gameState; }
void bunker_pad_walk(int held) { walkCalls++; walkHeld = held; }
void bunker_pad_settings(const PadSettings *settings) {}
static int scrolls;
static float scrolled, scrolledRight;
void bunker_pad_scroll(float x, float y, float right, float down) { scrolls++; scrolled += down; scrolledRight += right; }
@interface Recorder : UIView
@property(nonatomic) int began, moved, ended, cancelled, maxCount;
@property(nonatomic) CGPoint last;
@property(nonatomic) CGFloat farthestX;
@end
@implementation Recorder
+ (Class)layerClass { return CAMetalLayer.class; }
- (void)touchesBegan:(NSSet *)touches withEvent:(UIEvent *)event {
    self.began++;
    self.maxCount = MAX(self.maxCount, (int)[event touchesForView:self].count);
}
- (void)touchesMoved:(NSSet *)touches withEvent:(UIEvent *)event {
    self.moved++; self.last = [touches.anyObject locationInView:self];
    self.farthestX = MAX(self.farthestX, self.last.x);
}
- (void)touchesEnded:(NSSet *)touches withEvent:(UIEvent *)event { self.ended++; }
- (void)touchesCancelled:(NSSet *)touches withEvent:(UIEvent *)event { self.cancelled++; }
@end
@interface Clock : NSObject
@property(nonatomic) CFTimeInterval timestamp;
@end
@implementation Clock
@end

#define CHECK(c) if (!(c)) return @#c
static NSString *check(void) {
    Recorder *game = [Recorder new];
    window.rootViewController.view = game;
    [window layoutIfNeeded];
    GCController *device = [GCController controllerWithExtendedGamepad];
    GCExtendedGamepad *p = device.extendedGamepad;
    CHECK(p && device.isSnapshot);
    LTPad *bridge = [LTPad new]; [bridge bind:device]; [bridge sample];
    Clock *clock = [Clock new];
    void (^frame)(double) = ^(double t){ clock.timestamp=t; [bridge frame:(CADisplayLink *)clock]; };
    [p.leftThumbstick setValueForXAxis:1 yAxis:0];
    frame(1); frame(1.25);
    CHECK(game.began == 1 && game.moved == 1 && game.last.x > game.bounds.size.width*.22);
    [p.rightThumbstick setValueForXAxis:.8 yAxis:.3];
    [p.buttonA setValue:1]; frame(1.30);
    CHECK(game.began == 2 && game.maxCount == 2 && game.farthestX > game.bounds.size.width*.5);
    [p.buttonA setValue:0]; frame(1.35);
    CHECK(game.ended == 1);
    [p.leftThumbstick setValueForXAxis:0 yAxis:0];
    [p.rightThumbstick setValueForXAxis:0 yAxis:0]; frame(1.4);
    CHECK(game.ended == 2);
    [p.dpad setValueForXAxis:-1 yAxis:0]; frame(1.45); frame(1.7);
    CHECK(game.began == 3 && game.last.x < game.bounds.size.width*.22);
    [p.buttonB setValue:1]; frame(1.75);
    [p.buttonY setValue:1]; frame(1.8); frame(1.85);
    CHECK(back == 1 && skip == 1);
    [p.buttonB setValue:0]; [p.buttonY setValue:0]; [p.dpad setValueForXAxis:0 yAxis:0]; frame(1.9);
    // The direct buttons are reported once per press; a trigger once per pull past half.
    [p.buttonX setValue:1]; [p.leftShoulder setValue:1]; frame(1.95); frame(2.0);
    [p.buttonX setValue:0]; [p.leftShoulder setValue:0]; [p.rightShoulder setValue:1]; frame(2.05);
    CHECK(presses[PAD_BTN_X] == 1 && presses[PAD_BTN_LB] == 1 && presses[PAD_BTN_RB] == 1);
    [p.rightShoulder setValue:0];
    [p.rightTrigger setValue:.4]; frame(2.1); CHECK(presses[PAD_BTN_RT] == 0);
    [p.rightTrigger setValue:.6]; frame(2.15); [p.rightTrigger setValue:.9]; frame(2.2);
    [p.rightTrigger setValue:.3]; frame(2.25); [p.rightTrigger setValue:.7]; frame(2.3);
    CHECK(presses[PAD_BTN_RT] == 1);
    [p.rightTrigger setValue:0]; [p.leftTrigger setValue:1]; frame(2.35); [p.leftTrigger setValue:0];
    CHECK(presses[PAD_BTN_LT] == 1);
    // On an Xbox layout the Menu button is the game's; View opens the Bunker.
    [p.buttonMenu setValue:1]; frame(2.4); [p.buttonMenu setValue:0]; frame(2.45);
    CHECK(presses[PAD_BTN_MENU] == 1);
    // In a battle the D-pad is buttons and puts no finger on the movement stick; the stick still moves.
    int began = game.began;
    gameState.screen = PAD_SCREEN_BATTLE;
    [p.dpad setValueForXAxis:0 yAxis:1]; frame(2.5); frame(2.75); frame(2.8);
    CHECK(presses[PAD_BTN_DPAD_UP] == 1 && presses[PAD_BTN_DPAD_RIGHT] == 0 && game.began == began);
    [p.dpad setValueForXAxis:1 yAxis:0]; frame(2.85); [p.dpad setValueForXAxis:0 yAxis:0]; frame(2.9);
    CHECK(presses[PAD_BTN_DPAD_RIGHT] == 1 && game.began == began);
    [p.dpad setValueForXAxis:0 yAxis:-1]; frame(2.91); frame(2.92); [p.dpad setValueForXAxis:0 yAxis:0]; frame(2.93);
    CHECK(presses[PAD_BTN_DPAD_DOWN] == 1 && presses[PAD_BTN_DPAD_LEFT] == 0 && game.began == began);
    // The ring is parked on the selected character while nothing aims it.
    gameState.park = 1; gameState.park_x = .25f; gameState.park_y = .75f; frame(2.95);
    CHECK(fabs([bridge ringCentre].x - game.bounds.size.width*.25) < 1 && fabs([bridge ringCentre].y - game.bounds.size.height*.25) < 1);
    // Parked once: the right stick then moves the cursor away and it stays where it was put.
    [p.rightThumbstick setValueForXAxis:1 yAxis:0]; frame(2.96); [p.rightThumbstick setValueForXAxis:0 yAxis:0]; frame(2.97); frame(2.98);
    CHECK([bridge ringCentre].x > game.bounds.size.width*.25 + 1);
    gameState.park_x = .5f; frame(2.99);
    CHECK(fabs([bridge ringCentre].x - game.bounds.size.width*.5) < 1);
    gameState = (PadState){0};
    // Walking: the push stays within 0.35 cm of where the finger went down.
    gameState.walking = 1;
    [p.leftThumbstick setValueForXAxis:1 yAxis:0]; frame(3.0); frame(3.25);
    CGFloat push = game.last.x - game.bounds.size.width*.22;
    CHECK(game.began == began + 1 && push > 1 && push <= pad_walk_radius(163 * UIScreen.mainScreen.nativeScale) / UIScreen.mainScreen.nativeScale + .5);
    CHECK(walkHeld == 1);
    gameState.walking = 0; frame(3.3);
    CHECK(walkHeld == 0 && game.last.x - game.bounds.size.width*.22 > push);
    [p.leftThumbstick setValueForXAxis:0 yAxis:0]; frame(3.35);
    // The ring fades a second after it was last aimed and comes back with the next aim.
    [p.rightThumbstick setValueForXAxis:.5 yAxis:0]; frame(3.4); [p.rightThumbstick setValueForXAxis:0 yAxis:0]; frame(3.45);
    CHECK([bridge ringOpacity] == 1);
    frame(4.35); CHECK([bridge ringOpacity] > 0 && [bridge ringOpacity] < 1);
    frame(4.6); CHECK([bridge ringOpacity] == 0);
    [p.rightThumbstick setValueForXAxis:.5 yAxis:0]; frame(4.65); CHECK([bridge ringOpacity] == 1);
    [p.rightThumbstick setValueForXAxis:0 yAxis:0]; frame(4.66);
    // A dialog or the field's prompt: while the ring was just aimed A still taps; once it is at rest A is the game side's.
    gameState.screen = PAD_SCREEN_FIELD; gameState.park = 0; gameState.confirm = 1;
    began = game.began;
    [p.buttonA setValue:1]; frame(4.67); [p.buttonA setValue:0]; frame(4.68);
    CHECK(presses[PAD_BTN_A] == 0 && game.began == began + 1);
    frame(5.8);
    [p.buttonA setValue:1]; frame(5.81); [p.buttonA setValue:0]; frame(5.82);
    CHECK(presses[PAD_BTN_A] == 1 && game.began == began + 1);
    // With nothing to confirm, A at rest is a tap where the ring was left.
    gameState.confirm = 0;
    [p.buttonA setValue:1]; frame(5.9); [p.buttonA setValue:0]; frame(5.95);
    CHECK(presses[PAD_BTN_A] == 1 && game.began == began + 2);
    // In the menus the stick scrolls the list and puts no finger on the movement stick.
    gameState.screen = PAD_SCREEN_MENUS; began = game.began;
    [p.leftThumbstick setValueForXAxis:0 yAxis:-1]; frame(6); frame(6.3); frame(6.35);
    CHECK(scrolls > 0 && scrolled > 0 && scrolledRight == 0 && game.began == began);
    [p.leftThumbstick setValueForXAxis:0 yAxis:0]; frame(6.4);
    // Sideways too: the game side uses the way the list scrolls.
    scrolled = 0;
    [p.leftThumbstick setValueForXAxis:1 yAxis:0]; frame(6.45); frame(6.5);
    CHECK(scrolledRight > 0 && scrolled == 0 && game.began == began);
    scrolledRight = 0;
    [p.leftThumbstick setValueForXAxis:-1 yAxis:0]; frame(6.55); frame(6.6);
    CHECK(scrolledRight < 0 && game.began == began);
    [p.leftThumbstick setValueForXAxis:0 yAxis:0]; frame(6.95);
    gameState.screen = PAD_SCREEN_FIELD; int cancelled = game.cancelled;
    [p.dpad setValueForXAxis:-1 yAxis:0]; frame(8); frame(8.25);
    [bridge detach]; CHECK(game.cancelled == cancelled + 1);
    [p.dpad setValueForXAxis:0 yAxis:0];
    UIView *menu = [UIView new]; window.rootViewController.view = menu;
    UIButton *button = [UIButton buttonWithType:UIButtonTypeSystem]; [menu addSubview:button];
    [window layoutIfNeeded]; button.frame = menu.bounds;
    [button addAction:[UIAction actionWithHandler:^(UIAction *action){ taps++; }] forControlEvents:UIControlEventTouchUpInside];
    began = game.began;
    [bridge bind:device]; [bridge sample];
    [p.buttonA setValue:1]; frame(8.5); [p.buttonA setValue:0]; frame(8.55);
    CHECK(taps == 1 && game.began == began);
    [bridge detach]; return @"PASS";
}
@interface Scene : UIResponder <UIWindowSceneDelegate>
@end
@implementation Scene
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    window.rootViewController = [UIViewController new]; [window makeKeyAndVisible];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,NSEC_PER_SEC),dispatch_get_main_queue(),^{
        NSString *result;
        @try { result = check(); } @catch (NSException *exception) { result = exception.description; }
        NSURL *documents = [NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
        [result writeToURL:[documents URLByAppendingPathComponent:@"result"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
    });
}
@end
@interface App : UIResponder <UIApplicationDelegate>
@end
@implementation App
@end
int main(int argc,char **argv) { @autoreleasepool { return UIApplicationMain(argc, argv, nil, @"App"); } }
