package org.veritr1x.bunker;

import android.app.Activity;
import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.hardware.input.InputManager;
import android.os.SystemClock;
import android.view.*;
import android.webkit.WebView;
import android.widget.ImageView;
import android.widget.PopupWindow;
import java.util.Locale;

/** The most recently used gamepad owns the controller gesture. */
final class PadInput implements InputManager.InputDeviceListener, Choreographer.FrameCallback {
    boolean sendingTouch;
    private final Window.Callback target;
    private final View root;
    private final InputManager devices;
    private final boolean game;
    private final Runnable toggle, back;
    private final Cursor cursor = new Cursor();
    private final int[] origin = new int[2];
    private PopupWindow cursorWindow;
    private final boolean[] contact = new boolean[2];
    private final float[] x = new float[2], y = new float[2];
    private final MotionEvent.PointerProperties[] ids = new MotionEvent.PointerProperties[2];
    private final MotionEvent.PointerCoords[] coords = new MotionEvent.PointerCoords[2];
    private long downAt, anchoredAt, lastFrame;
    private int device = -1, width, height;
    private float lx, ly, rx, ry, hx, hy, px, py;
    private boolean focused, scheduled, visible, finger;
    private final Rect visibleArea = new Rect();
    // controller_rules.h's buttons; the game side decides what each one does on the screen it shows.
    static final int BTN_X = 1, BTN_Y = 2, BTN_LB = 4, BTN_RB = 5, BTN_LT = 6, BTN_RT = 7, BTN_L3 = 8, BTN_R3 = 9,
        BTN_MENU = 10, BTN_DPAD_UP = 11, BTN_DPAD_RIGHT = 12, BTN_A = 13, BTN_DPAD_LEFT = 14, BTN_B = 3;
    // Added to BTN_B: Back itself goes to the game as the Back key, so the game side only closes what Back does not reach.
    static final int HOST_BACK = 0x40;
    private static final int SCREEN_BATTLE = 1, SCREEN_MENUS = 2;
    // tools/controller.conf (Pod Programs' Controller page), read each time this window takes the controller.
    private float cursorSpeed = 1, deadZone = 1;
    private boolean ringFade = true, gamepad = true;
    private final float[] state = new float[8], limited = new float[2];
    private final int[] triggers = {1, 1};
    private long aimedAt, watchUntil;
    private float markX = Float.NaN, markY = Float.NaN;
    private boolean battle, menus, canConfirm, popover, confirming, walking, walkHeld, parked;
    private final java.io.File settingsFile;
    private static native void gameButton(int button);
    private static native void gameWalk(boolean held);
    private static native float[] gameSettings(String path);
    private static native void gameState(float[] out);
    private static native void gameScroll(float x, float y, float right, float down);
    // reincomp's native controller (mobile-pad.h): a press of a button the game side owns goes to it, and the
    // ring marks its focus. OWN_*: XInput's bits, and the movement stick.
    private static native int nativePad(int buttons, float x, float y, float ringX, float ringY, int flags, float[] park);
    private static native void nativePadSettings(String path);
    private static final int OWN_ARROWS = 0xF, OWN_A = 0x1000, OWN_B = 0x2000, OWN_STICK = 0x10000;
    private int owned, forwarded;
    private final float[] parkAt = new float[3];
    private float parkSeen;
    private static int xinput(int mask) {
        return (bit(mask, BTN_DPAD_UP) ? 1 : 0) | (bit(mask, DOWN) ? 2 : 0) | (bit(mask, BTN_DPAD_LEFT) ? 4 : 0) |
            (bit(mask, BTN_DPAD_RIGHT) ? 8 : 0) | (bit(mask, BTN_A) ? OWN_A : 0) | (bit(mask, BTN_B) ? OWN_B : 0);
    }
    private void nativeSample(int pressed) {
        // A press goes to the game side when it owned that button as the press began, and stays there until let go.
        forwarded = game ? (forwarded & xinput(logical)) | (xinput(pressed) & owned) : 0;
        if (!game) { owned = 0; return; }
        boolean stick = (owned & OWN_STICK) != 0;
        int flags = (device >= 0 && focused && !overGamePage() ? 1 : 0) | (rx != 0 || ry != 0 ? 2 : 0) | (finger ? 4 : 0) |
            (contact[0] && !stick ? 8 : 0) | (walking ? 16 : 0) | (flying() ? 32 : 0);
        float w = Math.max(1, width), h = Math.max(1, height);
        try {
            owned = nativePad(forwarded, stick ? lx : 0, stick ? -ly : 0, px / w, 1 - py / h, flags, parkAt);
        } catch (UnsatisfiedLinkError unavailable) { owned = forwarded = 0; return; }
        // A held D-pad the game side no longer owns (the screen changed under it) is this side's again.
        forwarded &= owned | ~OWN_ARROWS;
        if (parkAt[2] != parkSeen) {
            parkSeen = parkAt[2];
            if (bounds()) { px = parkAt[0] * width; py = (1 - parkAt[1]) * height; parked = true; showCursor(); }
        }
    }
    private static native float ringOpacity(float seconds, boolean fade);
    private static native float walkRadius(float dpi);
    private static native void walkLimit(float ox, float oy, float[] point, float radius);
    private static native boolean trigger(int[] armed, int slot, float value);
    // The free camera (free_cam.c): both sticks pressed together switch it where Pod Programs > Mods allows it.
    // While it is flown the controller is the camera's: the left stick moves, the right stick looks, the
    // triggers sink and rise, A is fast. B and the Bunker's button stay what they are.
    private static native void freeCamToggle();
    private static native void freeCamFollow(boolean fixed);
    private static native boolean freeCamActive();
    private static native boolean profileActive();
    private static native void profileCenter();
    private static native void profileRequest();
    private boolean tracking() {
        try { return profileActive(); } catch (UnsatisfiedLinkError unavailable) { return false; }
    }
    private static native void freeCamPad(float lx, float ly, float rx, float ry, float lt, float rt, boolean fast, float seconds);
    private boolean bothSticks, flyFast;
    private float leftTrigger, rightTrigger;
    private boolean flying() {
        if (!game) return false;
        try { return freeCamActive(); } catch (UnsatisfiedLinkError unavailable) { return false; }
    }

    PadInput(Activity activity, Window window, Window.Callback target, boolean game, Runnable toggle, Runnable back) {
        this.target = target;
        this.game = game;
        this.toggle = toggle;
        this.back = back;
        root = window.getDecorView();
        devices = activity.getSystemService(InputManager.class);
        settingsFile = new java.io.File(new java.io.File(activity.getFilesDir(), "tools"), "controller.conf");
        for (int i = 0; i < 2; i++) {
            ids[i] = new MotionEvent.PointerProperties();
            coords[i] = new MotionEvent.PointerCoords();
        }
    }

    void focus(boolean active) {
        if (active == focused) return;
        focused = active;
        if (active) {
            devices.registerInputDeviceListener(this, null);
            loadSettings();
            watchKeyboard();
        }
        else {
            devices.unregisterInputDeviceListener(this);
            reset();
            finger = false;
        }
    }
    private boolean hasKeyboard;
    // Emulators and tablets always report a keyboard, and looking at the game costs
    // it frames. Look only once a key has been used.
    private boolean keyboardUsed;
    private long keysFrom, keysWaiting;
    private final android.os.Handler later = new android.os.Handler(android.os.Looper.getMainLooper());
    private long nextSettings, settingsStamp;
    private void watchKeyboard() {
        if (!game || !focused) return;
        hasKeyboard = false;
        for (int id : devices.getInputDeviceIds()) {
            InputDevice input = devices.getInputDevice(id);
            if (input != null && !input.isVirtual() && input.getKeyboardType() == InputDevice.KEYBOARD_TYPE_ALPHABETIC) {
                hasKeyboard = true;
                schedule();
                break;
            }
        }
        if (!hasKeyboard) { keys = 0; schedule(); }
    }
    public void onInputDeviceAdded(int id) { watchKeyboard(); }
    // With a controller in hand and nothing pressed, look at the game twice a second: a battle
    // that starts marks its selected character without waiting for a button.
    private final Runnable glance = new Runnable() {
        @Override public void run() {
            if (!focused || !game || (device < 0 && !(hasKeyboard && keyboardUsed))) { glancing = false; return; }
            schedule();
            root.postDelayed(this, 500);
        }
    };
    private boolean glancing;
    public void onInputDeviceChanged(int id) { if (id == device) releasePad(); watchKeyboard(); }
    public void onInputDeviceRemoved(int id) { if (id == device) releasePad(); watchKeyboard(); }

    private boolean controllerSource(InputEvent e) {
        return e.isFromSource(InputDevice.SOURCE_GAMEPAD) || e.isFromSource(InputDevice.SOURCE_JOYSTICK);
    }
    private boolean controller(InputEvent e) {
        InputDevice d = e.getDevice();
        if (!focused || d == null || d.isVirtual()) return false;
        if (!d.supportsSource(InputDevice.SOURCE_GAMEPAD) &&
            !(d.supportsSource(InputDevice.SOURCE_JOYSTICK) && d.hasKeys(KeyEvent.KEYCODE_BUTTON_A)[0])) return false;
        refreshSettings();
        return gamepad;
    }
    private void refreshSettings() {
        long now = SystemClock.uptimeMillis();
        if (now < nextSettings) return;
        nextSettings = now + 1000;
        if (settingsFile.lastModified() != settingsStamp) loadSettings();
        try { nativePadSettings(settingsFile.getPath()); } catch (UnsatisfiedLinkError unavailable) { }
    }
    private void releasePad() {
        long keyboard = keys, host = hostKeys;
        reset();
        keys = keyboard; hostKeys = host;
        if (keys != 0 || hostKeys != 0) schedule();
    }
    private void selectDevice(int id) {
        if (device != -1 && id != device) releasePad();
        device = id;
    }
    private static boolean stickPair(MotionEvent e, int x, int y) {
        InputDevice.MotionRange a = e.getDevice().getMotionRange(x, e.getSource());
        InputDevice.MotionRange b = e.getDevice().getMotionRange(y, e.getSource());
        return a != null && b != null && a.getMin() < 0 && a.getMax() > 0 && b.getMin() < 0 && b.getMax() > 0;
    }
    static boolean launcherButton(int key, int vendor, String name) {
        String label = name.toLowerCase(Locale.ROOT);
        boolean sony = vendor == 0x054c || label.contains("dualshock") || label.contains("dualsense");
        return key == (sony ? KeyEvent.KEYCODE_BUTTON_START : KeyEvent.KEYCODE_BUTTON_SELECT);
    }
    /** The menu button: the centre button that does not open the Bunker. */
    static boolean menuButton(int key, int vendor, String name) {
        return (key == KeyEvent.KEYCODE_BUTTON_START || key == KeyEvent.KEYCODE_BUTTON_SELECT) && !launcherButton(key, vendor, name);
    }
    private void command(int button) {
        // Keep reading the game's state for a moment: the press may start a battle's marker.
        if (button != 0) { watchUntil = SystemClock.uptimeMillis() + 1000; schedule(); }
        if (game) try { gameButton(button); } catch (UnsatisfiedLinkError unavailable) {
            android.util.Log.w("Bunker", "Controller game actions unavailable", unavailable);
        }
    }
    private void loadSettings() {
        settingsStamp = settingsFile.lastModified();
        // The launcher's pane has no native game library.
        if (!game) {
            gamepad = true;
            try (java.io.BufferedReader file = new java.io.BufferedReader(new java.io.FileReader(settingsFile))) {
                String line;
                while ((line = file.readLine()) != null) {
                    if (line.equals("gamepad=off")) gamepad = false;
                    if (line.equals("gamepad=on")) gamepad = true;
                }
            } catch (java.io.IOException ignored) {}
            if (!gamepad && device >= 0) releasePad();
            return;
        }
        try {
            float[] values = gameSettings(settingsFile.getPath());
            if (values == null || values.length < 6) return;
            cursorSpeed = values[0]; deadZone = values[1]; ringFade = values[5] != 0;
            gamepad = values.length < 7 || values[6] != 0;
            if (!gamepad && device >= 0) releasePad();
        } catch (UnsatisfiedLinkError unavailable) {
            android.util.Log.w("Bunker", "Controller settings unavailable", unavailable);
        }
    }
    /** What the game shows now: in a battle the D-pad is buttons, and the ring marks the selected character. */
    private void readState() {
        if (!game) return;
        try { gameState(state); } catch (UnsatisfiedLinkError unavailable) { return; }
        battle = state[0] == SCREEN_BATTLE;
        menus = state[0] == SCREEN_MENUS;
        canConfirm = state[5] != 0;
        popover = state[6] != 0;
        walking = state[4] != 0;
    }
    private void walk(boolean held) {
        if (held == walkHeld) return;
        walkHeld = held;
        if (game) try { gameWalk(held); } catch (UnsatisfiedLinkError unavailable) { /* walking still limits the push */ }
    }
    // The sticks (right and up positive) and triggers for a mod's control program in the field.
    private static native void gamePad(boolean field, float lx, float ly, float rx, float ry, float lt, float rt);
    private static native int mappedInputs(int screen, int pad, long keys, float lt, float rt, float[] levels);
    private final float[] cameraLevels = new float[2];
    private long keys, hostKeys;
    private int buttons, logical, axes;
    private static final int DOWN = 15, FORWARD = 16, WEST = 17, BACKWARD = 18, EAST = 19, WALK = 20, TOGGLE = 21;

    // The compact keyboard positions in mobile_bindings.h, independent of the
    // Android key code range. Keep text input and system shortcuts with Android.
    static int keyIndex(int key) {
        if (key >= KeyEvent.KEYCODE_A && key <= KeyEvent.KEYCODE_Z) return key - KeyEvent.KEYCODE_A;
        if (key >= KeyEvent.KEYCODE_1 && key <= KeyEvent.KEYCODE_9) return 26 + key - KeyEvent.KEYCODE_1;
        if (key >= KeyEvent.KEYCODE_F1 && key <= KeyEvent.KEYCODE_F12) return 42 + key - KeyEvent.KEYCODE_F1;
        switch (key) {
        case KeyEvent.KEYCODE_0: return 35;
        case KeyEvent.KEYCODE_ENTER: return 36;
        case KeyEvent.KEYCODE_TAB: return 37;
        case KeyEvent.KEYCODE_SPACE: return 38;
        case KeyEvent.KEYCODE_SHIFT_LEFT: case KeyEvent.KEYCODE_SHIFT_RIGHT: return 39;
        case KeyEvent.KEYCODE_PAGE_UP: return 40;
        case KeyEvent.KEYCODE_PAGE_DOWN: return 41;
        case KeyEvent.KEYCODE_DPAD_UP: return 54;
        case KeyEvent.KEYCODE_DPAD_LEFT: return 55;
        case KeyEvent.KEYCODE_DPAD_DOWN: return 56;
        case KeyEvent.KEYCODE_DPAD_RIGHT: return 57;
        default: return -1;
        }
    }
    static int padIndex(int key) {
        switch (key) {
        case KeyEvent.KEYCODE_BUTTON_A: return BTN_A;
        case KeyEvent.KEYCODE_BUTTON_B: return BTN_B;
        case KeyEvent.KEYCODE_BUTTON_X: return BTN_X;
        case KeyEvent.KEYCODE_BUTTON_Y: return BTN_Y;
        case KeyEvent.KEYCODE_BUTTON_L1: return BTN_LB;
        case KeyEvent.KEYCODE_BUTTON_R1: return BTN_RB;
        case KeyEvent.KEYCODE_BUTTON_L2: return BTN_LT;
        case KeyEvent.KEYCODE_BUTTON_R2: return BTN_RT;
        case KeyEvent.KEYCODE_BUTTON_THUMBL: return BTN_L3;
        case KeyEvent.KEYCODE_BUTTON_THUMBR: return BTN_R3;
        case KeyEvent.KEYCODE_DPAD_UP: return BTN_DPAD_UP;
        case KeyEvent.KEYCODE_DPAD_DOWN: return DOWN;
        case KeyEvent.KEYCODE_DPAD_LEFT: return BTN_DPAD_LEFT;
        case KeyEvent.KEYCODE_DPAD_RIGHT: return BTN_DPAD_RIGHT;
        default: return 0;
        }
    }
    private static boolean bit(int mask, int n) { return (mask & (1 << n)) != 0; }
    private static final int[] DIRECT = { BTN_X, BTN_Y, BTN_LB, BTN_RB, BTN_LT, BTN_RT, BTN_L3, BTN_R3, BTN_MENU };
    private void sampleInputs() {
        int raw = buttons | axes;
        if (hy < -.5f) raw |= 1 << BTN_DPAD_UP;
        if (hy > .5f) raw |= 1 << DOWN;
        if (hx < -.5f) raw |= 1 << BTN_DPAD_LEFT;
        if (hx > .5f) raw |= 1 << BTN_DPAD_RIGHT;
        boolean play = game && !overGamePage(), camera = play && flying();
        int next = raw;
        if (play) try {
            int scope = camera ? 4 : battle && state[7] != 0 ? 3 : menus ? 2 : battle ? 1 : 0;
            next = mappedInputs(scope, raw, keys | hostKeys, leftTrigger, rightTrigger, cameraLevels);
            gamePad(scope == 0 && device >= 0, lx, -ly, rx, -ry, leftTrigger, rightTrigger);
        } catch (UnsatisfiedLinkError unavailable) { /* old game library */ }
        else releaseGamePad();
        int pressed = next & ~logical, released = logical & ~next;
        logical = next;
        nativeSample(pressed);
        if (play && (bit(pressed, TOGGLE) || (bit(raw, BTN_L3) && bit(raw, BTN_R3) && !bothSticks))) {
            bothSticks = bit(raw, BTN_L3) && bit(raw, BTN_R3);
            try { freeCamToggle(); } catch (UnsatisfiedLinkError unavailable) { }
            schedule(); return;
        }
        bothSticks = bit(raw, BTN_L3) && bit(raw, BTN_R3);
        if (bit(pressed, BTN_B) && (forwarded & OWN_B) == 0) {
            if (play && popover) command(BTN_B | HOST_BACK);
            else if (play && battle && state[7] != 0) command(BTN_B);
            else back.run();
        }
        if (play && bit(pressed, BTN_R3) && tracking()) {
            profileCenter();
            pressed &= ~(1 << BTN_R3);
        }
        if (camera) {
            if (bit(pressed, BTN_RB)) {
                try { profileRequest(); } catch (UnsatisfiedLinkError unavailable) { /* Older game library. */ }
            }
            if (bit(pressed, BTN_X) || bit(pressed, BTN_Y)) try {
                freeCamFollow(bit(pressed, BTN_Y));
            } catch (UnsatisfiedLinkError unavailable) { }
            flyFast = bit(next, BTN_A);
            return;
        }
        if (play) {
            for (int id : DIRECT) if (bit(pressed, id)) command(id);
            if (battle && (forwarded & OWN_ARROWS) == 0) {
                if (bit(pressed, BTN_DPAD_UP)) command(BTN_DPAD_UP);
                if (bit(pressed, BTN_DPAD_RIGHT)) command(BTN_DPAD_RIGHT);
                if (bit(pressed, BTN_DPAD_LEFT) && state[7] != 0) command(BTN_DPAD_LEFT);
                if (bit(pressed, DOWN) && state[7] != 0) command(DOWN);
            }
        }
        if (bit(pressed, BTN_A) && (forwarded & OWN_A) == 0) {
            confirming = play && canConfirm && !contact[1] && !visible;
            if (confirming) command(BTN_A);
            else if (!finger && bounds()) {
                parked = false; showCursor(); change(1, true, px, py);
            }
        }
        if (bit(released, BTN_A)) {
            if (!confirming && contact[1]) change(1, false, px, py);
            confirming = false;
        }
    }
    // HostKeys sends real press/release pairs for the emulator's movement
    // keys. Keep those physical keys in the same profile as a USB keyboard.
    void host(String name, boolean down) {
        if (!game || !focused || (down && (overGamePage() || editingText()))) return;
        int index;
        switch (name) {
        case "up": index = 54; break;
        case "left": index = 55; break;
        case "down": index = 56; break;
        case "right": index = 57; break;
        case "shift": index = 39; break;
        case "w": case "a": case "s": case "d": index = name.charAt(0) - 'a'; break;
        default: return;
        }
        hostKeys = down ? hostKeys | (1L << index) : hostKeys & ~(1L << index);
        readState();
        sampleInputs();
        schedule();
    }
    void releaseHost() { hostKeys = 0; schedule(); }
    private boolean editingText() {
        return root.getContext().getSystemService(android.view.inputmethod.InputMethodManager.class).isAcceptingText();
    }
    boolean key(KeyEvent e) {
        int key = e.getKeyCode();
        boolean down = e.getAction() == KeyEvent.ACTION_DOWN;
        if (!down && e.getAction() != KeyEvent.ACTION_UP) return false;
        if (focused && controllerSource(e)) {
            refreshSettings();
            if (!gamepad) return true; // Do not forward disabled controllers to Unity or the WebView.
        }
        if (controller(e)) {
            if (e.getDeviceId() != device && (!down || e.getRepeatCount() != 0)) return true;
            InputDevice d = e.getDevice();
            if (launcherButton(key, d.getVendorId(), d.getName())) {
                selectDevice(e.getDeviceId());
                if (down && e.getRepeatCount() == 0) { cancelTouches(); toggle.run(); }
                return true;
            }
            int index = menuButton(key, d.getVendorId(), d.getName()) ? BTN_MENU : padIndex(key);
            if (index == 0 || (!game && index != BTN_A && index != BTN_B && index != BTN_DPAD_UP &&
                index != DOWN && index != BTN_DPAD_LEFT && index != BTN_DPAD_RIGHT)) return false;
            selectDevice(e.getDeviceId());
            buttons = down ? buttons | 1 << index : buttons & ~(1 << index);
        } else {
            if (!game || !focused || !e.isFromSource(InputDevice.SOURCE_KEYBOARD) || e.getDeviceId() < 0) return false;
            if (key == KeyEvent.KEYCODE_ESCAPE && !overGamePage() && !editingText()) {
                if (down && e.getRepeatCount() == 0) back.run();
                return true;
            }
            int index = keyIndex(key);
            if (HostKeys.connected() && (index == 0 || index == 3 || index == 18 || index == 22 ||
                    index == 39 || index >= 54)) return true;
            if (index < 0 || index == 50 || index == 52) return false; // F9 and F11 stay with the host
            long bit = 1L << index;
            if (((keys | keysWaiting) & bit) == 0 && (!down || e.isCtrlPressed() || e.isAltPressed() || e.isMetaPressed() ||
                overGamePage() || editingText()))
                return false;
            if (!keyboardUsed) {
                // The first key: the game has not said yet which screen it shows. Ask, and act in a few frames.
                keyboardUsed = true;
                keysFrom = SystemClock.uptimeMillis() + 100;
                readState();
            }
            // Presses and releases keep their order.
            if (keysWaiting != 0 || SystemClock.uptimeMillis() < keysFrom) {
                keysWaiting |= bit;
                later.postAtTime(() -> { if (!down) keysWaiting &= ~bit; applyKey(bit, down); }, keysFrom);
                return true;
            }
            applyKey(bit, down);
            return true;
        }
        readState();
        sampleInputs();
        schedule();
        return true;
    }
    private void applyKey(long bit, boolean down) {
        if (!focused) return;
        keys = down ? keys | bit : keys & ~bit;
        readState();
        sampleInputs();
        schedule();
    }
    private float direction(int positive, int negative) {
        return (bit(logical, positive) ? 1 : 0) - (bit(logical, negative) ? 1 : 0);
    }
    boolean motion(MotionEvent e) {
        if (!focused || !e.isFromSource(InputDevice.SOURCE_JOYSTICK) ||
            e.getActionMasked() != MotionEvent.ACTION_MOVE) return false;
        if (!controller(e) || !stickPair(e, MotionEvent.AXIS_X, MotionEvent.AXIS_Y)) return true;
        float x = e.getAxisValue(MotionEvent.AXIS_X), y = e.getAxisValue(MotionEvent.AXIS_Y);
        boolean z = stickPair(e, MotionEvent.AXIS_Z, MotionEvent.AXIS_RZ);
        boolean look = z || stickPair(e, MotionEvent.AXIS_RX, MotionEvent.AXIS_RY);
        float aimX = look ? e.getAxisValue(z ? MotionEvent.AXIS_Z : MotionEvent.AXIS_RX) : 0;
        float aimY = look ? e.getAxisValue(z ? MotionEvent.AXIS_RZ : MotionEvent.AXIS_RY) : 0;
        if (device != e.getDeviceId() && Math.hypot(x, y) < .24f * deadZone &&
            Math.hypot(aimX, aimY) < .265f * deadZone && e.getAxisValue(MotionEvent.AXIS_HAT_X) == 0 &&
            e.getAxisValue(MotionEvent.AXIS_HAT_Y) == 0 && e.getAxisValue(MotionEvent.AXIS_LTRIGGER) < .5f &&
            e.getAxisValue(MotionEvent.AXIS_RTRIGGER) < .5f && e.getAxisValue(MotionEvent.AXIS_BRAKE) < .5f &&
            e.getAxisValue(MotionEvent.AXIS_GAS) < .5f) return true;
        selectDevice(e.getDeviceId());
        lx = x; ly = y; rx = aimX; ry = aimY;
        float left = gain(lx, ly, Math.min(.9f, .24f * deadZone)), right = gain(rx, ry, Math.min(.9f, .265f * deadZone));
        lx *= left; ly *= left; rx *= right; ry *= right;
        hx = e.getAxisValue(MotionEvent.AXIS_HAT_X); hy = e.getAxisValue(MotionEvent.AXIS_HAT_Y);
        if (game) try {
            // Controllers report a trigger on one of two axes each.
            float lt = Math.max(e.getAxisValue(MotionEvent.AXIS_LTRIGGER), e.getAxisValue(MotionEvent.AXIS_BRAKE));
            float rt = Math.max(e.getAxisValue(MotionEvent.AXIS_RTRIGGER), e.getAxisValue(MotionEvent.AXIS_GAS));
            leftTrigger = lt; rightTrigger = rt;
            if (trigger(triggers, 0, lt)) axes |= 1 << BTN_LT;
            if (trigger(triggers, 1, rt)) axes |= 1 << BTN_RT;
            if (lt < .25f) axes &= ~(1 << BTN_LT);
            if (rt < .25f) axes &= ~(1 << BTN_RT);
            readState();
            sampleInputs();
        } catch (UnsatisfiedLinkError unavailable) { /* no direct buttons without the game library */ }
        schedule();
        return true;
    }
    static float gain(float x, float y, float dead) {
        float r = (float)Math.hypot(x, y);
        return r <= dead ? 0 : (Math.min(1, r) - dead) / ((1 - dead) * r);
    }
    void physicalTouch(MotionEvent e) {
        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) {
            cancelTouches();
            hideCursor();
            parked = false; markX = markY = Float.NaN;
            walk(false);
            finger = true;
        } else if (e.getActionMasked() == MotionEvent.ACTION_UP || e.getActionMasked() == MotionEvent.ACTION_CANCEL) {
            finger = false;
            // Resume an active pad only. A touch-only frame can park the ring on a
            // battle portrait with no controller polling to clear it on scene change.
            if (device >= 0 || keys != 0 || hostKeys != 0) schedule();
        }
    }
    private void reset() {
        later.removeCallbacksAndMessages(null);
        keysWaiting = 0;
        cancelTouches();
        if (device >= 0 || keys != 0) command(0);
        Choreographer.getInstance().removeFrameCallback(this);
        scheduled = false; lastFrame = 0;
        buttons = axes = logical = 0; keys = hostKeys = 0; bothSticks = false; leftTrigger = rightTrigger = 0; lx = ly = rx = ry = hx = hy = 0; device = -1;
        releaseGamePad();
        walk(false);
        parked = false; triggers[0] = triggers[1] = 1; markX = markY = Float.NaN;
        hideCursor();
    }
    private void releaseGamePad() {
        if (game) try { gamePad(false, 0, 0, 0, 0, 0, 0); } catch (UnsatisfiedLinkError unavailable) { /* old game library */ }
    }
    private void cancelTouches() {
        if (contact[0] || contact[1]) send(MotionEvent.ACTION_CANCEL, -1);
        contact[0] = contact[1] = false;
    }
    private boolean bounds() {
        int w = root.getWidth(), h = root.getHeight();
        if (w <= 0 || h <= 0) return false;
        if (w != width || h != height) {
            cancelTouches();
            px = width == 0 ? w * .5f : px * w / width;
            py = height == 0 ? h * .5f : py * h / height;
            width = w; height = h;
            if (visible) placeCursor();
        }
        return true;
    }
    private void schedule() {
        if (focused && !scheduled) {
            scheduled = true;
            Choreographer.getInstance().postFrameCallback(this);
        }
    }
    private boolean webAt(View view, int sx, int sy) {
        if (!view.isShown() || !view.getGlobalVisibleRect(visibleArea) || !visibleArea.contains(sx, sy)) return false;
        if (view instanceof WebView) return true;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i = group.getChildCount()-1; i >= 0; i--)
                if (webAt(group.getChildAt(i), sx, sy)) return true;
        }
        return false;
    }
    private boolean overGamePage() {
        if (!game) return false;
        return webAt(root, (int)px, (int)py);
    }
    @Override public void doFrame(long time) {
        scheduled = false;
        if (focused) {
            refreshSettings();
            readState();
            sampleInputs();
        }
        if (focused && game && flying() && !overGamePage()) {
            // The controller flies the camera: no ring, no walking finger. Android's sticks count downward.
            cancelTouches();
            float seconds = lastFrame == 0 ? 1f/60 : Math.min(.05f, (time - lastFrame) * 1e-9f);
            lastFrame = time;
            try { freeCamPad(lx + direction(EAST, WEST), -ly + direction(FORWARD, BACKWARD), rx, -ry, cameraLevels[0], cameraLevels[1], flyFast, seconds); } catch (UnsatisfiedLinkError unavailable) { return; }
            // Once more with everything at rest, so the camera stops; then only when the controller moves again.
            if (lx != 0 || ly != 0 || rx != 0 || ry != 0 || leftTrigger > 0 || rightTrigger > 0 || keys != 0 || hostKeys != 0 || buttons != 0 || flyFast) schedule();
            else lastFrame = 0;
            return;
        }
        flyFast = false;
        if (game && (device >= 0 || (hasKeyboard && keyboardUsed)) && !glancing) { glancing = true; root.postDelayed(glance, 500); }
        if (!focused || finger || !bounds()) { lastFrame = 0; return; }
        float dt = lastFrame == 0 ? 1f/60 : Math.min(.05f, (time - lastFrame) * 1e-9f);
        lastFrame = time;
        if (game && tracking() && !overGamePage()) {
            freeCamPad(lx, -ly, rx, -ry, 0, 0, false, dt);
        } else if (rx != 0 || ry != 0) {
            px = Math.max(0, Math.min(width - 1, px + rx * height * dt * cursorSpeed));
            py = Math.max(0, Math.min(height - 1, py + ry * height * dt * cursorSpeed));
            parked = false;
            showCursor();
            if (contact[1]) drag(1, px, py);
        } else if (device >= 0 && battle && state[1] != 0 && !contact[1] && !overGamePage()) {
            // The ring marks the selected character; the game gives the place as a share of the screen, from the bottom left.
            float mx = Math.max(0, Math.min(width - 1, state[2] * width)), my = Math.max(0, Math.min(height - 1, (1 - state[3]) * height));
            // Once per place: after that the cursor is the player's, until the selection moves.
            if (mx != markX || my != markY) { markX = px = mx; markY = py = my; parked = true; showCursor(); }
        } else if (parked && (!battle || state[1] == 0)) {
            parked = false;  // the portrait is covered or gone: the ring fades from where it stood
            aimedAt = time;
        }
        if (!battle) markX = markY = Float.NaN;  // the next battle marks its first character again
        fade(time);
        float dx = direction(EAST, WEST), dy = direction(BACKWARD, FORWARD);
        if (!(battle && !overGamePage()) && dx == 0 && dy == 0 && (forwarded & OWN_ARROWS) == 0) {
            dx = direction(BTN_DPAD_RIGHT, BTN_DPAD_LEFT);
            dy = direction(DOWN, BTN_DPAD_UP);
        }
        walking |= bit(logical, WALK);
        if (dx == 0 && dy == 0 && (owned & OWN_STICK) == 0) { dx = lx; dy = ly; }
        float scale = Math.max(1, (float)Math.hypot(dx, dy));
        dx /= scale; dy /= scale;
        if (!game || ((dx != 0 || dy != 0) && overGamePage())) {
            change(0, false, x[0], y[0]);
            if (dx != 0 || dy != 0) scroll(dx * dt * 14, dy * dt * 14);
        } else if (menus) {
            // In the menus the stick and the D-pad scroll the list under the ring, either way (the game side uses the
            // way the list scrolls); nothing is there to walk on.
            change(0, false, x[0], y[0]);
            if (dx != 0 || dy != 0) try { gameScroll(px / width, 1 - py / height, dx * dt * 1.6f, dy * dt * 1.6f); } catch (UnsatisfiedLinkError unavailable) { /* no list scrolls */ }
        } else if (dx == 0 && dy == 0) change(0, false, x[0], y[0]);
        else {
            float ax = width * Keyboard.ANCHOR_X, ay = height * Keyboard.ANCHOR_Y;
            if (!contact[0]) {
                anchoredAt = time;
                change(0, true, ax, ay);
            } else if (time - anchoredAt >= 200_000_000L) {
                limited[0] = ax + dx * height * .15f; limited[1] = ay + dy * height * .15f;
                if (walking) try {
                    // A push of 0.35 cm is a walk to the game, whatever the screen's size.
                    walkLimit(ax, ay, limited, walkRadius(root.getResources().getDisplayMetrics().xdpi));
                } catch (UnsatisfiedLinkError unavailable) { /* runs instead */ }
                drag(0, limited[0], limited[1]);
            }
        }
        walk(walking && contact[0]);
        boolean watching = game && device >= 0 && (battle || (visible && ringFade) || SystemClock.uptimeMillis() < watchUntil);
        if (rx != 0 || ry != 0 || dx != 0 || dy != 0 || keys != 0 || hostKeys != 0 || buttons != 0 || watching) schedule();
        else lastFrame = 0;
    }
    /** The ring is full for a moment after it was last aimed, then fades away; the next aim shows it again. */
    private void fade(long time) {
        if (!visible) return;
        if (aimedAt == 0 || parked) { aimedAt = time; }
        float opacity = 1;
        if (game && !parked && !contact[1]) try {
            opacity = ringOpacity((time - aimedAt) * 1e-9f, ringFade);
        } catch (UnsatisfiedLinkError unavailable) { /* stays visible */ }
        if (opacity <= 0) { hideCursor(); return; }
        if (cursorWindow != null && cursorWindow.getContentView() != null) cursorWindow.getContentView().setAlpha(opacity);
    }
    private void scroll(float dx, float dy) {
        MotionEvent.PointerCoords at = coords[0];
        at.clear(); at.x = px; at.y = py;
        at.setAxisValue(MotionEvent.AXIS_HSCROLL, dx);
        at.setAxisValue(MotionEvent.AXIS_VSCROLL, -dy);
        ids[0].id = 0; ids[0].toolType = MotionEvent.TOOL_TYPE_MOUSE;
        long now = SystemClock.uptimeMillis();
        MotionEvent e = MotionEvent.obtain(now, now, MotionEvent.ACTION_SCROLL, 1, ids, coords,
            0, 0, 1, 1, 0, 0, InputDevice.SOURCE_MOUSE, 0);
        try { target.dispatchGenericMotionEvent(e); } finally { e.recycle(); }
    }
    private void change(int slot, boolean down, float nx, float ny) {
        if (down == contact[slot]) return;
        boolean other = contact[1 - slot];
        if (down && !other) downAt = SystemClock.uptimeMillis();
        contact[slot] = true; x[slot] = nx; y[slot] = ny;
        int action = down ? (other ? MotionEvent.ACTION_POINTER_DOWN : MotionEvent.ACTION_DOWN)
                          : (other ? MotionEvent.ACTION_POINTER_UP : MotionEvent.ACTION_UP);
        send(action, slot);
        contact[slot] = down;
    }
    private void drag(int slot, float nx, float ny) {
        x[slot] = nx; y[slot] = ny;
        send(MotionEvent.ACTION_MOVE, -1);
    }
    private void send(int action, int changed) {
        int n = 0;
        for (int i = 0; i < 2; ++i) if (contact[i]) {
            if (i == changed && (action == MotionEvent.ACTION_POINTER_UP || action == MotionEvent.ACTION_POINTER_DOWN))
                action |= n << MotionEvent.ACTION_POINTER_INDEX_SHIFT;
            ids[n].id = i; ids[n].toolType = MotionEvent.TOOL_TYPE_FINGER;
            coords[n].clear(); coords[n].x = x[i]; coords[n].y = y[i];
            coords[n].pressure = 1; coords[n].size = .1f; n++;
        }
        MotionEvent event = MotionEvent.obtain(downAt, SystemClock.uptimeMillis(), action, n, ids, coords,
            0, 0, 1, 1, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0);
        sendingTouch = true;
        try { target.dispatchTouchEvent(event); } finally { sendingTouch = false; event.recycle(); }
    }
    private void placeCursor() {
        int radius = Math.max(6, Math.round(root.getResources().getDisplayMetrics().density * 8));
        if (!game) {
            cursor.setBounds((int)px-radius, (int)py-radius, (int)px+radius, (int)py+radius);
            return;
        }
        // Unity can put its SurfaceView above the activity's decor, including its ViewOverlay.
        // A non-touchable child window stays visible over that surface and passes taps through.
        if (cursorWindow == null) {
            ImageView image = new ImageView(root.getContext());
            image.setBackground(cursor);
            cursorWindow = new PopupWindow(image, radius*2, radius*2, false);
            cursorWindow.setTouchable(false);
            cursorWindow.setClippingEnabled(false);
            cursorWindow.setInputMethodMode(PopupWindow.INPUT_METHOD_NOT_NEEDED);
            if (android.os.Build.VERSION.SDK_INT >= 29) cursorWindow.setIsLaidOutInScreen(true);
        }
        root.getLocationOnScreen(origin);
        int cx = origin[0] + Math.round(px) - radius, cy = origin[1] + Math.round(py) - radius;
        if (cursorWindow.isShowing()) cursorWindow.update(cx, cy, radius*2, radius*2);
        else if (root.isAttachedToWindow()) cursorWindow.showAtLocation(root, Gravity.TOP | Gravity.LEFT, cx, cy);
    }
    private void showCursor() {
        aimedAt = 0;
        schedule();  // the frames that fade it
        placeCursor();
        if (!visible && !game) root.getOverlay().add(cursor);
        visible = true;
    }
    private void hideCursor() {
        if (cursorWindow != null) cursorWindow.dismiss();
        if (visible && !game) root.getOverlay().remove(cursor);
        visible = false;
    }
    private static final class Cursor extends Drawable {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        @Override public void draw(Canvas c) {
            Rect b = getBounds(); float r = b.width() * .37f;
            paint.setStyle(Paint.Style.STROKE); paint.setColor(Color.BLACK); paint.setStrokeWidth(r * .60f);
            c.drawCircle(b.exactCenterX(), b.exactCenterY(), r, paint);
            paint.setColor(Color.WHITE); paint.setStrokeWidth(r * .28f);
            c.drawCircle(b.exactCenterX(), b.exactCenterY(), r, paint);
        }
        @Override public void setAlpha(int alpha) {}
        @Override public void setColorFilter(ColorFilter filter) {}
        @Override public int getOpacity() { return android.graphics.PixelFormat.TRANSLUCENT; }
    }
}
