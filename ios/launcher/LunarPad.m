#import <GameController/GameController.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#include "controller_actions.h"
#include "free_cam.h"
#include <math.h>

UIWindow *LTPadWindow(void);
void LTPadToggle(void);
void LTPadBack(void);

// Feed only Unity's view responder, which converts touches into engine input.
// Each stick/face-button contact keeps its identity for the whole gesture.
@interface LTGameTouch : UITouch
@property(nonatomic, weak) UIView *surface;
@property(nonatomic) CGPoint point, previous;
@property(nonatomic) UITouchPhase state;
@property(nonatomic) NSTimeInterval time;
@end
@implementation LTGameTouch
- (UIView *)view { return self.surface; }
- (UIWindow *)window { return self.surface.window; }
- (CGPoint)locationInView:(UIView *)view { return [self.surface convertPoint:self.point toView:view]; }
- (CGPoint)previousLocationInView:(UIView *)view { return [self.surface convertPoint:self.previous toView:view]; }
- (CGPoint)preciseLocationInView:(UIView *)view { return [self locationInView:view]; }
- (CGPoint)precisePreviousLocationInView:(UIView *)view { return [self previousLocationInView:view]; }
- (NSTimeInterval)timestamp { return self.time; }
- (UITouchPhase)phase { return self.state; }
- (UITouchType)type { return UITouchTypeDirect; }
- (NSUInteger)tapCount { return 1; }
- (CGFloat)majorRadius { return 1; }
- (CGFloat)majorRadiusTolerance { return 0; }
- (CGFloat)force { return 1; }
- (CGFloat)maximumPossibleForce { return 1; }
@end

@interface LTPadEvent : UIEvent
@property(nonatomic, copy) NSSet<UITouch *> *contacts;
@end
@implementation LTPadEvent
- (NSSet<UITouch *> *)allTouches { return self.contacts; }
- (NSSet<UITouch *> *)touchesForView:(UIView *)view {
    NSMutableSet *set = [NSMutableSet set];
    for (UITouch *touch in self.contacts) if (touch.view == view) [set addObject:touch];
    return set;
}
- (NSSet<UITouch *> *)touchesForWindow:(UIWindow *)window {
    NSMutableSet *set = [NSMutableSet set];
    for (UITouch *touch in self.contacts) if (touch.window == window) [set addObject:touch];
    return set;
}
- (NSArray<UITouch *> *)coalescedTouchesForTouch:(UITouch *)touch { return @[touch]; }
- (NSArray<UITouch *> *)predictedTouchesForTouch:(UITouch *)touch { return @[]; }
- (UIEventType)type { return UIEventTypeTouches; }
- (NSTimeInterval)timestamp { return self.contacts.anyObject.timestamp; }
@end

static CGPoint Axis(GCControllerDirectionPad *axis, CGFloat dead) {
    CGFloat x = axis.xAxis.value, y = -axis.yAxis.value;
    CGFloat len = hypot(x, y);
    CGFloat scale = len > dead ? (MIN(1, len) - dead) / ((1 - dead) * len) : 0;
    return CGPointMake(x * scale, y * scale);
}
static id Ancestor(UIView *view, Class cls) {
    for (; view; view = view.superview) if ([view isKindOfClass:cls]) return view;
    return nil;
}
static BOOL IsSony(GCExtendedGamepad *pad) {
    if ([pad isKindOfClass:GCDualShockGamepad.class]) return YES;
    if (@available(iOS 14.5, *)) return [pad isKindOfClass:GCDualSenseGamepad.class];
    return NO;
}

// tools/controller.conf, written by Pod Programs' Controller page (android_controller.py).
static NSString *gSettingsPath;

@interface LTPad : NSObject
@end
@implementation LTPad {
    GCController *_controller;
    CADisplayLink *_frames;
    __weak UIWindow *_window;
    CGSize _size;
    CGPoint _point, _down;
    UIView *_cursor;
    LTGameTouch *_move, *_press;
    __weak UIView *_uiPress;
    BOOL _dragged;
    CFTimeInterval _lastFrame, _anchoredAt;
    NSUInteger _mask;
    GCControllerButtonInput *_launcherButton, *_menuButton;
    GCSystemGestureState _previousGesture, _previousMenuGesture;
    PadSettings _settings;
    PadState _state;
    int _armed[2];
    BOOL _padUp, _padRight, _padLeft, _parked, _walkHeld, _touching, _confirming, _recenter;
    CGPoint _touchpad, _mark;
    BOOL _marked;
    CFTimeInterval _aimedAt, _settingsCheckedAt, _clock;
    NSDate *_settingsStamp;
}
- (instancetype)init {
    if ((self = [super init])) { pad_settings_defaults(&_settings); _armed[0] = _armed[1] = 1; }
    return self;
}
// The choices are read again when the file changes, so one made in Pod Programs applies on the way back to the game.
- (void)settings:(CFTimeInterval)now {
    if (!gSettingsPath || (_settingsCheckedAt && now - _settingsCheckedAt < 1)) return;
    _settingsCheckedAt = now ?: 1;
    NSDate *stamp = [NSFileManager.defaultManager attributesOfItemAtPath:gSettingsPath error:nil].fileModificationDate;
    if (stamp == _settingsStamp || [stamp isEqualToDate:_settingsStamp]) return;
    _settingsStamp = stamp;
    pad_settings_load(gSettingsPath.fileSystemRepresentation, &_settings);
    bunker_pad_settings(&_settings);
}
- (void)walk:(BOOL)held {
    if (held == _walkHeld) return;
    _walkHeld = held;
    bunker_pad_walk(held);
}
- (CGPoint)ringCentre { return _point; }
- (CGFloat)ringOpacity { return _cursor.superview ? _cursor.alpha : 0; }
- (void)touch:(LTGameTouch *)touch phase:(UITouchPhase)phase at:(CGPoint)point {
    touch.previous = phase == UITouchPhaseBegan ? point : touch.point;
    touch.point = point; touch.state = phase; touch.time = NSProcessInfo.processInfo.systemUptime;
    NSMutableSet *all = [NSMutableSet setWithObject:touch];
    if (_move) [all addObject:_move];
    if (_press) [all addObject:_press];
    LTPadEvent *event = [LTPadEvent new]; event.contacts = all;
    NSSet *changed = [NSSet setWithObject:touch];
    switch (phase) {
        case UITouchPhaseBegan: [touch.surface touchesBegan:changed withEvent:event]; break;
        case UITouchPhaseMoved: [touch.surface touchesMoved:changed withEvent:event]; break;
        case UITouchPhaseEnded: [touch.surface touchesEnded:changed withEvent:event]; break;
        case UITouchPhaseCancelled: [touch.surface touchesCancelled:changed withEvent:event]; break;
        default: break;
    }
    touch.state = UITouchPhaseStationary;
}
- (void)cancel {
    if (_move) { [self touch:_move phase:UITouchPhaseCancelled at:_move.point]; _move = nil; }
    if (_press) { [self touch:_press phase:UITouchPhaseCancelled at:_press.point]; _press = nil; }
    _uiPress = nil; [_cursor removeFromSuperview]; _lastFrame = 0;
    _padUp = _padRight = _padLeft = _parked = _touching = _marked = NO; _armed[0] = _armed[1] = 1;
    [self walk:NO];
    bunker_pad_request(BUNKER_PAD_CLEAR);
}
- (void)cursor {
    if (!_cursor) {
        _cursor = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 16, 16)];
        _cursor.userInteractionEnabled = NO; _cursor.isAccessibilityElement = NO;
        _cursor.layer.cornerRadius = 8; _cursor.layer.borderColor = UIColor.whiteColor.CGColor;
        _cursor.layer.borderWidth = 2; _cursor.layer.shadowColor = UIColor.blackColor.CGColor;
        _cursor.layer.shadowOpacity = 1; _cursor.layer.shadowRadius = 1; _cursor.layer.shadowOffset = CGSizeZero;
    }
    if (_cursor.superview != _window) [_window addSubview:_cursor];
    _cursor.center = _point; _cursor.alpha = 1; _aimedAt = 0;
}
- (void)scroll:(UIScrollView *)scroll x:(CGFloat)dx y:(CGFloat)dy {
    if (!scroll || !scroll.scrollEnabled) return;
    UIEdgeInsets inset = scroll.adjustedContentInset;
    CGPoint offset = scroll.contentOffset;
    offset.x = MAX(-inset.left, MIN(scroll.contentSize.width - scroll.bounds.size.width + inset.right, offset.x + dx));
    offset.y = MAX(-inset.top, MIN(scroll.contentSize.height - scroll.bounds.size.height + inset.bottom, offset.y + dy));
    [scroll setContentOffset:offset animated:NO];
}
- (void)activate:(UIView *)view {
    WKWebView *web = Ancestor(view, WKWebView.class);
    if (web) {
        CGPoint p = [_window convertPoint:_point toView:web];
        // Use the visual viewport for pages which are zoomed or use a desktop viewport.
        // bunker-text: code
        NSString *tapAtCursor = @"const v=visualViewport; const el=document.elementFromPoint(x*v.width,y*v.height); if(el){el.focus?.();el.click?.();}";
        // bunker-text: end
        [web callAsyncJavaScript:tapAtCursor
            arguments:@{@"x":@(p.x / MAX(1,web.bounds.size.width)), @"y":@(p.y / MAX(1,web.bounds.size.height))}
            inFrame:nil inContentWorld:WKContentWorld.pageWorld completionHandler:nil];
        return;
    }
    UIControl *control = Ancestor(view, UIControl.class);
    if (control && control.enabled) {
        if ([control isKindOfClass:UITextField.class]) [control becomeFirstResponder];
        else if ([control isKindOfClass:UIButton.class] && ((UIButton *)control).showsMenuAsPrimaryAction) {
            if (@available(iOS 17.4,*)) [control performPrimaryAction];
            else [control accessibilityActivate];
        } else [control sendActionsForControlEvents:UIControlEventTouchUpInside];
        return;
    }
    for (UIView *v = view; v; v = v.superview) if ([v accessibilityActivate]) break;
}
- (NSUInteger)buttons {
    GCExtendedGamepad *p = _controller.extendedGamepad;
    BOOL touchpadPress = NO;
    if (@available(iOS 14.5, *)) if (_settings.touchpad && [p isKindOfClass:GCDualSenseGamepad.class])
        touchpadPress = ((GCDualSenseGamepad *)p).touchpadButton.isPressed;  // pressing the touchpad taps, like Cross
    return (p.buttonA.isPressed || touchpadPress ? 1 : 0) | (p.buttonB.isPressed ? 2 : 0) |
           (p.buttonY.isPressed ? 4 : 0) | (_launcherButton.isPressed ? 8 : 0) | (p.buttonX.isPressed ? 16 : 0) |
           (p.leftShoulder.isPressed ? 32 : 0) | (p.rightShoulder.isPressed ? 64 : 0) |
           (p.leftThumbstickButton.isPressed ? 128 : 0) | (p.rightThumbstickButton.isPressed ? 256 : 0) |
           (_menuButton.isPressed ? 512 : 0);
}
- (void)sample {
    UIWindow *window = LTPadWindow();
    NSUInteger mask = [self buttons];
    if (!window || window != _window || !CGSizeEqualToSize(_size, window.bounds.size)) {
        [self cancel];
        _point = CGPointMake(window.bounds.size.width * .5, window.bounds.size.height * .5);
        _window = window; _size = window.bounds.size; _mask = mask;
    }
    if (!window || _size.width < 1 || _size.height < 1) return;
    NSUInteger pressed = mask & ~_mask, released = _mask & ~mask;
    _mask = mask;
    if (pressed & 8) { [self cancel]; LTPadToggle(); return; }
    // Both sticks pressed together switch the free camera (free_cam.c), where Pod Programs > Mods allows it.
    if ((mask & 384) == 384 && (pressed & 384)) { [self cancel]; free_cam_request_toggle(); return; }
    // While it is flown the controller is the camera's (-frame: hands it the sticks). B stays Back.
    if (free_cam_active() && !(pressed & 2)) {
        if (pressed & 16) free_cam_request_follow(FREE_CAM_RELATIVE);  // X
        else if (pressed & 4) free_cam_request_follow(FREE_CAM_FIXED);  // Y
        else if (pressed & 64) free_cam_request_follow(FREE_CAM_AUTOMATA);  // RB
        return;
    }
    // AUTOMATA: R3 recenters the camera behind the character (-frame hands it over) instead of reaching the game.
    if (free_cam_mode() == FREE_CAM_AUTOMATA && (pressed & 256)) { _recenter = YES; pressed &= ~(NSUInteger)256; }
    UIView *root = window.rootViewController.view;
    UIView *hit = [window hitTest:_point withEvent:nil];
    BOOL game = [root.layer isKindOfClass:CAMetalLayer.class] && (hit == root || [hit isDescendantOfView:root]) &&
                !Ancestor(hit, WKWebView.class) && !window.rootViewController.presentedViewController;
    if (pressed & 2) {
        WKWebView *page = Ancestor(hit, WKWebView.class);
        if (page.canGoBack) [page goBack];
        else if (game || ([root.layer isKindOfClass:CAMetalLayer.class] && !window.rootViewController.presentedViewController))
            bunker_pad_request(PAD_BTN_B);
        else LTPadBack();
        return;
    }
    // The game side decides what each of these does on the screen it shows (controller_rules.c).
    static const struct { NSUInteger bit; int button; } direct[] = {{4, PAD_BTN_Y}, {16, PAD_BTN_X}, {32, PAD_BTN_LB},
        {64, PAD_BTN_RB}, {128, PAD_BTN_L3}, {256, PAD_BTN_R3}, {512, PAD_BTN_MENU}};
    GCExtendedGamepad *p = _controller.extendedGamepad;
    BOOL lt = pad_trigger(&_armed[0], p.leftTrigger.value), rt = pad_trigger(&_armed[1], p.rightTrigger.value);
    if (game) {
        for (size_t i = 0; i < sizeof direct / sizeof *direct; i++) if (pressed & direct[i].bit) bunker_pad_request(direct[i].button);
        if (lt) bunker_pad_request(PAD_BTN_LT);
        if (rt) bunker_pad_request(PAD_BTN_RT);
    }
    // With the ring at rest, A belongs to a dialog's button or the field's prompt when the game has one.
    if (pressed & 1) {
        bunker_pad_state(&_state);
        // A ring that never fades (the setting) is always where A taps.
        _confirming = game && _state.confirm && !_press && (_cursor.hidden || _cursor.alpha <= 0);
        if (_confirming) bunker_pad_request(PAD_BTN_A);
    }
    if (released & 1) { if (_confirming) { _confirming = NO; return; } }
    if ((pressed & 1) && !_confirming) {
        _parked = NO;
        [self cursor];
        if (game) {
            _press = [LTGameTouch new]; _press.surface = root;
            [self touch:_press phase:UITouchPhaseBegan at:[window convertPoint:_point toView:root]];
        } else { _uiPress = hit; _down = _point; _dragged = NO; }
    }
    if (released & 1) {
        if (_press) { [self touch:_press phase:UITouchPhaseEnded at:_press.point]; _press = nil; }
        else if (_uiPress && !_dragged && (hit == _uiPress || [hit isDescendantOfView:_uiPress] || [_uiPress isDescendantOfView:hit])) [self activate:_uiPress];
        _uiPress = nil;
    }
}
- (void)frame:(CADisplayLink *)link {
    _clock = link.timestamp;
    [self sample];
    UIWindow *window = _window;
    if (!window || window != LTPadWindow()) return;
    CFTimeInterval now = link.timestamp, dt = _lastFrame ? MIN(.05, now - _lastFrame) : 1./60;
    _lastFrame = now;
    [self settings:now];
    bunker_pad_state(&_state);
    GCExtendedGamepad *p = _controller.extendedGamepad;
    // AUTOMATA follows the character, who still walks by the left stick; the right stick turns the camera in the
    // field (the ring is then moved by the touchpad), and both sticks go raw: the camera has Automata's dead zone.
    BOOL automata = free_cam_mode() == FREE_CAM_AUTOMATA, turns = automata && _state.screen == PAD_SCREEN_FIELD && !_state.popover;
    if (automata) {
        const float left[2] = {p.leftThumbstick.xAxis.value, p.leftThumbstick.yAxis.value};
        const float right[2] = {turns ? p.rightThumbstick.xAxis.value : 0, turns ? p.rightThumbstick.yAxis.value : 0};
        free_cam_automata_pad(left, right, _recenter);
    }
    _recenter = NO;
    if (free_cam_active()) {
        // The left stick moves, the right stick looks, the triggers sink and rise, A is fast. Axis counts downward.
        CGPoint move = Axis(p.leftThumbstick, MIN(.9, .24 * _settings.dead_zone));
        CGPoint look = Axis(p.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
        const float left[2] = {(float)move.x, (float)-move.y}, right[2] = {(float)look.x, (float)-look.y};
        free_cam_pad(left, right, p.leftTrigger.value, p.rightTrigger.value, p.buttonA.isPressed, (float)dt);
        return;
    }
    UIView *root = window.rootViewController.view, *hit = [window hitTest:_point withEvent:nil];
    BOOL game = [root.layer isKindOfClass:CAMetalLayer.class] && !window.rootViewController.presentedViewController && !Ancestor(hit, WKWebView.class);
    BOOL battle = game && _state.screen == PAD_SCREEN_BATTLE;
    CGPoint aim = turns ? CGPointZero : Axis(p.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
    aim.x *= _settings.cursor_speed * dt; aim.y *= _settings.cursor_speed * dt;
    // A finger on the DualSense touchpad moves the ring as far as it travels: the pad's height is the screen's.
    CGPoint finger = CGPointZero;
    BOOL touching = NO;
    if (@available(iOS 14.5, *)) if (_settings.touchpad && [p isKindOfClass:GCDualSenseGamepad.class]) {
        GCControllerDirectionPad *surface = ((GCDualSenseGamepad *)p).touchpadPrimary;
        finger = CGPointMake(surface.xAxis.value, -surface.yAxis.value);
        touching = finger.x || finger.y;
        if (touching && _touching) { aim.x += (finger.x - _touchpad.x) * .5 * 1920. / 1080.; aim.y += (finger.y - _touchpad.y) * .5; }
    }
    _touching = touching; _touchpad = finger;
    if (aim.x || aim.y) {
        CGPoint before = _point;
        _point.x = MAX(0,MIN(_size.width-1,_point.x + aim.x*_size.height));
        _point.y = MAX(0,MIN(_size.height-1,_point.y + aim.y*_size.height));
        _parked = NO;
        [self cursor];
        if (_press) [self touch:_press phase:UITouchPhaseMoved at:[window convertPoint:_point toView:_press.surface]];
        if (_uiPress && (_dragged || hypot(_point.x-_down.x,_point.y-_down.y)>5)) {
            _dragged = YES;
            [self scroll:Ancestor(_uiPress, UIScrollView.class) x:before.x-_point.x y:before.y-_point.y];
        }
    }
    else if (battle && _state.park && !_press) {
        // The ring marks the selected character; the game gives the place as a share of the screen, from the bottom left.
        CGPoint mark = CGPointMake(MAX(0,MIN(_size.width-1,_state.park_x*_size.width)), MAX(0,MIN(_size.height-1,(1-_state.park_y)*_size.height)));
        // Once per place: after that the cursor is the player's, until the selection moves.
        if (!_marked || !CGPointEqualToPoint(mark, _mark)) { _mark = _point = mark; _marked = _parked = YES; [self cursor]; }
    } else if (_parked && (!battle || !_state.park)) {
        _parked = NO; _aimedAt = now;  // the portrait is covered or gone: the ring fades from where it stood
    }
    if (!battle) _marked = NO;  // the next battle marks its first character again
    if (_cursor.superview) {
        // Full for a moment after it was last aimed, then it fades away; the next aim shows it again.
        if (!_aimedAt || _parked || _press || _uiPress) _aimedAt = now;
        _cursor.alpha = game ? pad_ring_opacity(now - _aimedAt, _settings.ring_fade) : 1;
        if (_cursor.alpha <= 0) [_cursor removeFromSuperview];
    }
    CGPoint stick = Axis(p.dpad, 0);
    if (battle) {
        // Auto (up), speed (right), and the first skill in real-time battles (left).
        BOOL up = stick.y < -.5, right = stick.x > .5, left = stick.x < -.5;
        if (up && !_padUp) bunker_pad_request(PAD_BTN_DPAD_UP);
        if (right && !_padRight) bunker_pad_request(PAD_BTN_DPAD_RIGHT);
        if (left && !_padLeft) bunker_pad_request(PAD_BTN_DPAD_LEFT);
        _padUp = up; _padRight = right; _padLeft = left;
        stick = CGPointZero;
    } else _padUp = _padRight = _padLeft = NO;
    if (!stick.x && !stick.y) stick = Axis(p.leftThumbstick, MIN(.9, .24 * _settings.dead_zone));
    if (_move && (!game || (!stick.x && !stick.y))) {
        [self touch:_move phase:game ? UITouchPhaseEnded : UITouchPhaseCancelled at:_move.point]; _move = nil;
    }
    if (!stick.x && !stick.y) { [self walk:NO]; return; }
    if (game && _state.screen == PAD_SCREEN_MENUS) {
        // In the menus the stick and the D-pad scroll the list under the ring, either way (the game side uses the
        // way the list scrolls); nothing is there to walk on.
        if (_move) { [self touch:_move phase:UITouchPhaseCancelled at:_move.point]; _move = nil; }
        [self walk:NO];
        bunker_pad_scroll(_point.x / _size.width, 1 - _point.y / _size.height, stick.x * dt * 1.6, stick.y * dt * 1.6);
        return;
    }
    if (!game) {
        [self walk:NO];
        [self scroll:Ancestor(hit, UIScrollView.class) x:stick.x*900*dt y:stick.y*900*dt];
        return;
    }
    CGSize size = root.bounds.size;
    CGPoint anchor = CGPointMake(size.width*.22, size.height*.70);
    if (!_move) {
        _move = [LTGameTouch new]; _move.surface = root; _anchoredAt = now;
        [self touch:_move phase:UITouchPhaseBegan at:anchor];
    } else if (now - _anchoredAt >= .2) {
        float x = anchor.x + stick.x*size.height*.15, y = anchor.y + stick.y*size.height*.15;
        // A push of 0.35 cm is a walk to the game. UIKit has no dpi: 163 points to the inch on a phone, 132 on an iPad.
        CGFloat scale = window.screen.nativeScale ?: 1;
        CGFloat dpi = (UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad ? 132 : 163) * scale;
        if (_state.walking) pad_walk_limit(anchor.x, anchor.y, &x, &y, pad_walk_radius(dpi) / scale);
        [self touch:_move phase:UITouchPhaseMoved at:CGPointMake(x, y)];
    }
    [self walk:_state.walking && _move];
}
- (void)bind:(GCController *)controller {
    _controller = controller;
    GCExtendedGamepad *p = controller.extendedGamepad;
    _launcherButton = IsSony(p) ? p.buttonMenu : p.buttonOptions;
    _previousGesture = _launcherButton.preferredSystemGestureState;
    if (_launcherButton.isBoundToSystemGesture) _launcherButton.preferredSystemGestureState = GCSystemGestureStateDisabled;
    // The other centre button is the game's menu button. On a PlayStation controller that is Create,
    // which iOS uses for screenshots and recordings: the game takes it while it has the controller.
    _menuButton = IsSony(p) ? p.buttonOptions : p.buttonMenu;
    _previousMenuGesture = _menuButton.preferredSystemGestureState;
    if (_menuButton.isBoundToSystemGesture) _menuButton.preferredSystemGestureState = GCSystemGestureStateDisabled;
    [self settings:0];
    _mask = [self buttons];
    _frames = [CADisplayLink displayLinkWithTarget:self selector:@selector(frame:)];
    [_frames addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}
- (void)attach {
    if (_controller || UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return;
    for (GCController *c in GCController.controllers) if (c.extendedGamepad) { [self bind:c]; break; }
}
- (void)detach {
    [self cancel]; [_frames invalidate]; _frames = nil;
    _launcherButton.preferredSystemGestureState = _previousGesture;
    _launcherButton = nil;
    _menuButton.preferredSystemGestureState = _previousMenuGesture;
    _menuButton = nil;
    _controller = nil; _window = nil; _size = CGSizeZero;
}
- (void)start {
    NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
    for (NSString *name in @[GCControllerDidConnectNotification, UIApplicationDidBecomeActiveNotification])
        [center addObserverForName:name object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) { [self attach]; }];
    [center addObserverForName:GCControllerDidDisconnectNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
        if (note.object == self->_controller) { [self detach]; [self attach]; }
    }];
    [center addObserverForName:UIApplicationWillResignActiveNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) { [self detach]; }];
    [self attach];
}
@end

void LTPadStart(NSString *toolsRoot) {
    static LTPad *pad;
    gSettingsPath = [toolsRoot stringByAppendingPathComponent:@"controller.conf"];
    dispatch_async(dispatch_get_main_queue(), ^{ pad = [LTPad new]; [pad start]; });
}
