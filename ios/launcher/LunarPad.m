#import <GameController/GameController.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#include "input/controller_actions.h"
#include "camera/free_cam.h"
#include "input/mobile_bindings.h"
#ifdef BUNKER_REAL_TIME
#include "real_time/real_time.h"
#endif

// GCKeyCode uses the USB keyboard page. Keep OS and app shortcuts available.
static uint64_t KeyboardState(void) {
    GCKeyboardInput *input = GCKeyboard.coalescedKeyboard.keyboardInput;
    if (!input) return 0;
    for (int code = 224; code <= 231; ++code)
        if (code != 225 && code != 229 && [input buttonForKeyCode:(GCKeyCode)code].isPressed) return 0;
    static const int rest[] = {40,43,44,225,75,78,58,59,60,61,62,63,64,65,66,67,68,69,82,80,81,79};
    uint64_t keys = 0;
    for (int i = 0; i < MB_KEYS; ++i) {
        GCKeyCode code = (GCKeyCode)(i < MB_ENTER ? 4 + i : rest[i - MB_ENTER]);
        if ([input buttonForKeyCode:code].isPressed) keys |= UINT64_C(1) << i;
    }
    if ([input buttonForKeyCode:(GCKeyCode)229].isPressed) keys |= UINT64_C(1) << MB_SHIFT;
    return keys;
}

static CGPoint Directions(unsigned mask, int up, int left, int down, int right) {
    return CGPointMake(!!(mask & MB_BIT(right)) - !!(mask & MB_BIT(left)),
                       !!(mask & MB_BIT(down)) - !!(mask & MB_BIT(up)));
}
enum { Launcher = 22, DPadDown = PAD_BTN_DPAD_DOWN };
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

// reincomp's native controller (mobile-pad.h): a press of a button the game side owns goes to it, and the
// ring marks its focus. The owned bits are XInput's, and 0x10000 the movement stick.
extern unsigned reincomp_pad_native(unsigned buttons, float x, float y, float ring_x, float ring_y, unsigned flags, float *park);
extern void reincomp_pad_settings(const char *path);
static unsigned gNativeOwned, gNativeForwarded;
static float gNativePark[3], gNativeSeen;
static unsigned NativeButtons(unsigned mask) {
    return (mask & MB_BIT(PAD_BTN_DPAD_UP) ? 1 : 0) | (mask & MB_BIT(15) ? 2 : 0) | (mask & MB_BIT(PAD_BTN_DPAD_LEFT) ? 4 : 0) |
           (mask & MB_BIT(PAD_BTN_DPAD_RIGHT) ? 8 : 0) | (mask & MB_BIT(PAD_BTN_A) ? 0x1000 : 0) | (mask & MB_BIT(PAD_BTN_B) ? 0x2000 : 0);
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
    unsigned _mask;
    MobileBindings _bindings;
    GCControllerButtonInput *_launcherButton, *_menuButton;
    GCSystemGestureState _previousGesture, _previousMenuGesture;
    PadSettings _settings;
    PadState _state;
    int _armed[2];
    BOOL _padUp, _padRight, _padLeft, _padDown, _parked, _walkHeld, _touching, _confirming;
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
    mb_load(&_bindings, gSettingsPath.fileSystemRepresentation);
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
    _padUp = _padRight = _padLeft = _padDown = _parked = _touching = _marked = NO; _armed[0] = _armed[1] = 1;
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
- (unsigned)buttons {
    GCExtendedGamepad *p = _controller.extendedGamepad;
    BOOL tap = NO;
    if (@available(iOS 14.5, *)) if (_settings.touchpad && [p isKindOfClass:GCDualSenseGamepad.class])
        tap = ((GCDualSenseGamepad *)p).touchpadButton.isPressed;
    pad_trigger(&_armed[0], p.leftTrigger.value);
    pad_trigger(&_armed[1], p.rightTrigger.value);
    CGPoint d = Axis(p.dpad, 0);
    return (p.buttonA.isPressed || tap ? MB_BIT(PAD_BTN_A) : 0) |
           (p.buttonB.isPressed ? MB_BIT(PAD_BTN_B) : 0) |
           (p.buttonX.isPressed ? MB_BIT(PAD_BTN_X) : 0) |
           (p.buttonY.isPressed ? MB_BIT(PAD_BTN_Y) : 0) |
           (p.leftShoulder.isPressed ? MB_BIT(PAD_BTN_LB) : 0) |
           (p.rightShoulder.isPressed ? MB_BIT(PAD_BTN_RB) : 0) |
           (!_armed[0] ? MB_BIT(PAD_BTN_LT) : 0) | (!_armed[1] ? MB_BIT(PAD_BTN_RT) : 0) |
           (p.leftThumbstickButton.isPressed ? MB_BIT(PAD_BTN_L3) : 0) |
           (p.rightThumbstickButton.isPressed ? MB_BIT(PAD_BTN_R3) : 0) |
           (_menuButton.isPressed ? MB_BIT(PAD_BTN_MENU) : 0) |
           (d.y < -.5 ? MB_BIT(PAD_BTN_DPAD_UP) : 0) | (d.y > .5 ? MB_BIT(DPadDown) : 0) |
           (d.x < -.5 ? MB_BIT(PAD_BTN_DPAD_LEFT) : 0) | (d.x > .5 ? MB_BIT(PAD_BTN_DPAD_RIGHT) : 0);
}
- (void)sample {
    UIWindow *window = LTPadWindow();
    BOOL reset = !window || window != _window || !CGSizeEqualToSize(_size, window.bounds.size);
    if (reset) {
        [self cancel];
        _point = CGPointMake(window.bounds.size.width * .5, window.bounds.size.height * .5);
        _window = window; _size = window.bounds.size;
    }
    if (!window || _size.width < 1 || _size.height < 1) return;
    UIView *root = window.rootViewController.view;
    UIView *hit = [window hitTest:_point withEvent:nil];
    BOOL game = [root.layer isKindOfClass:CAMetalLayer.class] && (hit == root || [hit isDescendantOfView:root]) &&
                !Ancestor(hit, WKWebView.class) && !window.rootViewController.presentedViewController;
    unsigned raw = [self buttons], mask = raw;
    if (game) {
        int scope = _state.screen;
#ifdef BUNKER_REAL_TIME
        if (scope == CB_BATTLE && real_time_active()) scope = CB_REALTIME;
#endif
        if (free_cam_active()) scope = CB_CAMERA;
        GCExtendedGamepad *p = _controller.extendedGamepad;
        mask = mb_sample(&_bindings, scope, raw, KeyboardState(), p.leftTrigger.value, p.rightTrigger.value);
        CGPoint move = Axis(p.leftThumbstick, MIN(.9, .24 * _settings.dead_zone));
        CGPoint aim = Axis(p.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
        mb_game_pad(p && scope == CB_FIELD, move.x, -move.y, aim.x, -aim.y, p.leftTrigger.value, p.rightTrigger.value);
        if ([GCKeyboard.coalescedKeyboard.keyboardInput buttonForKeyCode:(GCKeyCode)41].isPressed)
            mask |= MB_BIT(PAD_BTN_B); // Escape
        if ((raw & MB_BIT(PAD_BTN_L3)) && (raw & MB_BIT(PAD_BTN_R3))) mask |= MB_BIT(MB_TOGGLE);
    } else mb_game_pad(0, 0, 0, 0, 0, 0, 0);
    if (_launcherButton.isPressed) mask |= MB_BIT(Launcher);
    if (reset) _mask = mask;
    unsigned pressed = mask & ~_mask, released = _mask & ~mask;
    _mask = mask;
    if (pressed & MB_BIT(Launcher)) { [self cancel]; LTPadToggle(); return; }
    if (pressed & MB_BIT(MB_TOGGLE)) { [self cancel]; free_cam_request_toggle(); return; }
    if (game && (pressed & MB_BIT(PAD_BTN_R3)) && external_follow_active()) {
        external_follow_recenter(); pressed &= ~MB_BIT(PAD_BTN_R3);
    }
    if (game && free_cam_active() && !(pressed & MB_BIT(PAD_BTN_B))) {
        if (pressed & MB_BIT(PAD_BTN_RB)) external_follow_request();
        if (pressed & MB_BIT(PAD_BTN_X)) free_cam_request_follow(FREE_CAM_RELATIVE);
        else if (pressed & MB_BIT(PAD_BTN_Y)) free_cam_request_follow(FREE_CAM_FIXED);
        return;
    }
    {
        // The native controller: what the game side owns this frame, and where its focus stands.
        unsigned began = NativeButtons(pressed);
        gNativeForwarded = game ? (gNativeForwarded & NativeButtons(mask)) | (began & gNativeOwned) : 0;
        GCExtendedGamepad *pad = _controller.extendedGamepad;
        CGPoint move = (gNativeOwned & 0x10000) ? Axis(pad.leftThumbstick, MIN(.9, .24 * _settings.dead_zone)) : CGPointZero;
        CGPoint aim = Axis(pad.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
        unsigned flags = (game && pad ? 1 : 0) | (aim.x || aim.y ? 2 : 0) | (_move && !(gNativeOwned & 0x10000) ? 8 : 0) |
                         (free_cam_active() ? 32 : 0);
        gNativeOwned = game ? reincomp_pad_native(gNativeForwarded, move.x, -move.y, _point.x / _size.width,
                                                  1 - _point.y / _size.height, flags, gNativePark) : 0;
        gNativeForwarded &= gNativeOwned | ~0xFu;  // a held D-pad the game side no longer owns is this side's again
        if (gNativePark[2] != gNativeSeen) {
            gNativeSeen = gNativePark[2];
            _point = CGPointMake(gNativePark[0] * _size.width, (1 - gNativePark[1]) * _size.height);
            _parked = YES; [self cursor];
        }
        if (gNativeForwarded & 0x2000) pressed &= ~MB_BIT(PAD_BTN_B);
        if (gNativeForwarded & 0x1000) pressed &= ~MB_BIT(PAD_BTN_A);
    }
    if (pressed & MB_BIT(PAD_BTN_B)) {
        WKWebView *page = Ancestor(hit, WKWebView.class);
        if (page.canGoBack) [page goBack];
        else if (game || ([root.layer isKindOfClass:CAMetalLayer.class] && !window.rootViewController.presentedViewController))
            bunker_pad_request(mb_request(&_bindings, PAD_BTN_B));
        else LTPadBack();
        return;
    }
    if (game) {
        static const int direct[] = {PAD_BTN_X, PAD_BTN_Y, PAD_BTN_LB, PAD_BTN_RB, PAD_BTN_LT,
                                     PAD_BTN_RT, PAD_BTN_L3, PAD_BTN_R3, PAD_BTN_MENU};
        for (size_t i = 0; i < sizeof direct / sizeof *direct; i++)
            if (pressed & MB_BIT(direct[i])) bunker_pad_request(mb_request(&_bindings, direct[i]));
    }
    // With the ring at rest, A belongs to a dialog's button or the field's prompt when the game has one.
    if (pressed & MB_BIT(PAD_BTN_A)) {
        bunker_pad_state(&_state);
        // A ring that never fades (the setting) is always where A taps.
        _confirming = game && _state.confirm && !_press && (_cursor.hidden || _cursor.alpha <= 0);
        if (_confirming) bunker_pad_request(mb_request(&_bindings, PAD_BTN_A));
    }
    if (released & MB_BIT(PAD_BTN_A)) { if (_confirming) { _confirming = NO; return; } }
    if ((pressed & MB_BIT(PAD_BTN_A)) && !_confirming) {
        _parked = NO;
        [self cursor];
        if (game) {
            _press = [LTGameTouch new]; _press.surface = root;
            [self touch:_press phase:UITouchPhaseBegan at:[window convertPoint:_point toView:root]];
        } else { _uiPress = hit; _down = _point; _dragged = NO; }
    }
    if (released & MB_BIT(PAD_BTN_A)) {
        if (_press) { [self touch:_press phase:UITouchPhaseEnded at:_press.point]; _press = nil; }
        else if (_uiPress && !_dragged && (hit == _uiPress || [hit isDescendantOfView:_uiPress] || [_uiPress isDescendantOfView:hit])) [self activate:_uiPress];
        _uiPress = nil;
    }
}
- (void)frame:(CADisplayLink *)link {
    _clock = link.timestamp;
    BOOL enabled = _settings.gamepad;
    [self settings:_clock];
    if (enabled != _settings.gamepad) {
        [self detach];
        [self attach];
        return;
    }
    bunker_pad_state(&_state);
    [self sample];
    UIWindow *window = _window;
    if (!window || window != LTPadWindow()) return;
    CFTimeInterval now = link.timestamp, dt = _lastFrame ? MIN(.05, now - _lastFrame) : 1./60;
    _lastFrame = now;
    GCExtendedGamepad *p = _controller.extendedGamepad;
    CGPoint keys = Directions(_mask, MB_FORWARD, MB_WEST, MB_BACKWARD, MB_EAST);
    if (free_cam_active() && _bindings.scope == CB_CAMERA && !window.rootViewController.presentedViewController) {
        // The left stick moves, the right stick looks, the triggers sink and rise, A is fast. Axis counts downward.
        CGPoint move = Axis(p.leftThumbstick, MIN(.9, .24 * _settings.dead_zone));
        CGPoint look = Axis(p.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
        if (keys.x || keys.y) move = keys;
        const float left[2] = {(float)move.x, (float)-move.y}, right[2] = {(float)look.x, (float)-look.y};
        free_cam_pad(left, right, _bindings.lt, _bindings.rt, !!(_mask & MB_BIT(PAD_BTN_A)), (float)dt);
        return;
    }
    UIView *root = window.rootViewController.view, *hit = [window hitTest:_point withEvent:nil];
    BOOL game = [root.layer isKindOfClass:CAMetalLayer.class] && !window.rootViewController.presentedViewController && !Ancestor(hit, WKWebView.class);
    BOOL battle = game && _state.screen == PAD_SCREEN_BATTLE;
    CGPoint aim = Axis(p.rightThumbstick, MIN(.9, .265 * _settings.dead_zone));
    if (game && external_follow_active()) {
        if (!external_follow_pad(p.leftThumbstick.xAxis.value, p.leftThumbstick.yAxis.value,
                                 p.rightThumbstick.xAxis.value, p.rightThumbstick.yAxis.value)) {
            const float left[2] = {0,0}, right[2] = {(float)aim.x, (float)-aim.y};
            free_cam_pad(left, right, 0, 0, 0, (float)dt);
        }
        aim = CGPointZero;
    }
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
    else if (p && battle && _state.park && !_press) {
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
    CGPoint stick = game ? Directions(_mask, PAD_BTN_DPAD_UP, PAD_BTN_DPAD_LEFT, DPadDown, PAD_BTN_DPAD_RIGHT)
                         : Axis(p.dpad, 0);
    if (game && (gNativeForwarded & 0xF)) stick = CGPointZero;  // the D-pad moves the native focus
    if (battle) {
        // Auto (up), speed (right), and in real-time battles the first skill (left) and the camera style (down).
        BOOL up = stick.y < -.5, right = stick.x > .5, left = stick.x < -.5, down = stick.y > .5;
        if (up && !_padUp) bunker_pad_request(mb_request(&_bindings, PAD_BTN_DPAD_UP));
        if (right && !_padRight) bunker_pad_request(mb_request(&_bindings, PAD_BTN_DPAD_RIGHT));
        if (left && !_padLeft) bunker_pad_request(mb_request(&_bindings, PAD_BTN_DPAD_LEFT));
        if (down && !_padDown) bunker_pad_request(mb_request(&_bindings, PAD_BTN_DPAD_DOWN));
        _padUp = up; _padRight = right; _padLeft = left; _padDown = down;
        stick = CGPointZero;
    } else _padUp = _padRight = _padLeft = _padDown = NO;
    if (game && (keys.x || keys.y)) stick = keys;
    if (!stick.x && !stick.y && !(game && (gNativeOwned & 0x10000)))
        stick = Axis(p.leftThumbstick, MIN(.9, .24 * _settings.dead_zone));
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
        if (_state.walking || (_mask & MB_BIT(MB_WALK))) pad_walk_limit(anchor.x, anchor.y, &x, &y, pad_walk_radius(dpi) / scale);
        [self touch:_move phase:UITouchPhaseMoved at:CGPointMake(x, y)];
    }
    [self walk:(_state.walking || (_mask & MB_BIT(MB_WALK))) && _move];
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
    if (_frames) return;
    _frames = [CADisplayLink displayLinkWithTarget:self selector:@selector(frame:)];
    [_frames addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}
- (void)attach {
    if (_controller || UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return;
    [self settings:0];
    if (_settings.gamepad) {
        GCController *current = GCController.current;
        if (current.extendedGamepad) { [self bind:current]; return; }
        for (GCController *c in GCController.controllers) if (c.extendedGamepad) { [self bind:c]; return; }
    }
    // Keep keyboard sampling and the live setting check when pads are off.
    if (!_frames && (GCKeyboard.coalescedKeyboard || GCController.controllers.count)) [self bind:nil];
}
- (void)detach {
    [self cancel]; [_frames invalidate]; _frames = nil;
    _launcherButton.preferredSystemGestureState = _previousGesture;
    _launcherButton = nil;
    _menuButton.preferredSystemGestureState = _previousMenuGesture;
    _menuButton = nil;
    _bindings.started = 0;
    _bindings.block_keys = _bindings.block_pad = 0;
    mb_game_pad(0, 0, 0, 0, 0, 0, 0);
    _controller = nil; _window = nil; _size = CGSizeZero;
}
- (void)start {
    NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
    for (NSString *name in @[GCControllerDidConnectNotification, GCKeyboardDidConnectNotification, UIApplicationDidBecomeActiveNotification])
        [center addObserverForName:name object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) { [self attach]; }];
    [center addObserverForName:GCKeyboardDidDisconnectNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
        if (!self->_controller) { [self detach]; [self attach]; }
    }];
    [center addObserverForName:GCControllerDidBecomeCurrentNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
        GCController *pad = note.object;
        if (self->_settings.gamepad && pad != self->_controller && pad.extendedGamepad) {
            [self detach]; [self attach];
        }
    }];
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
    reincomp_pad_settings(gSettingsPath.fileSystemRepresentation);
    dispatch_async(dispatch_get_main_queue(), ^{ pad = [LTPad new]; [pad start]; });
}
