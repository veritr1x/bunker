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

/** One controller owns this window until it disconnects or the window loses focus. */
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
    private int device = -1, arrows, width, height;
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
    private boolean ringFade = true;
    private final float[] state = new float[8], limited = new float[2];
    private final int[] triggers = {1, 1};
    private long aimedAt, watchUntil;
    private float markX = Float.NaN, markY = Float.NaN;
    private boolean battle, menus, canConfirm, popover, confirming, walking, walkHeld, padUp, padRight, padLeft, parked;
    private final java.io.File settingsFile;
    private static native void gameButton(int button);
    private static native void gameWalk(boolean held);
    private static native float[] gameSettings(String path);
    private static native void gameState(float[] out);
    private static native void gameScroll(float x, float y, float right, float down);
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
    private static native void freeCamPad(float lx, float ly, float rx, float ry, float lt, float rt, boolean fast, float seconds);
    private boolean thumbLeft, thumbRight, flyFast;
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
        }
        else {
            devices.unregisterInputDeviceListener(this);
            reset();
            finger = false;
        }
    }
    public void onInputDeviceAdded(int id) {}
    // With a controller in hand and nothing pressed, look at the game twice a second: a battle
    // that starts marks its selected character without waiting for a button.
    private final Runnable glance = new Runnable() {
        @Override public void run() {
            if (!focused || !game || device < 0) { glancing = false; return; }
            schedule();
            root.postDelayed(this, 500);
        }
    };
    private boolean glancing;
    public void onInputDeviceChanged(int id) { if (id == device) reset(); }
    public void onInputDeviceRemoved(int id) { if (id == device) reset(); }

    private boolean controller(InputEvent e) {
        InputDevice d = e.getDevice();
        return focused && d != null && (d.supportsSource(InputDevice.SOURCE_GAMEPAD) ||
            d.supportsSource(InputDevice.SOURCE_JOYSTICK)) && (device == -1 || device == e.getDeviceId());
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
        if (!game) return;
        try {
            float[] values = gameSettings(settingsFile.getPath());
            if (values == null || values.length < 6) return;
            cursorSpeed = values[0]; deadZone = values[1]; ringFade = values[5] != 0;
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
    boolean key(KeyEvent e) {
        if (!controller(e)) return false;
        int key = e.getKeyCode();
        boolean down = e.getAction() == KeyEvent.ACTION_DOWN;
        if (!down && e.getAction() != KeyEvent.ACTION_UP) return false;
        boolean first = down && e.getRepeatCount() == 0;
        InputDevice d = e.getDevice();
        if (launcherButton(key, d.getVendorId(), d.getName())) {
            device = e.getDeviceId();
            if (first) { cancelTouches(); toggle.run(); }
            return true;
        }
        if (menuButton(key, d.getVendorId(), d.getName())) {
            if (!game) return false;
            device = e.getDeviceId();
            if (first && !overGamePage()) command(BTN_MENU);
            return true;
        }
        if (key == KeyEvent.KEYCODE_BUTTON_THUMBL) thumbLeft = down;
        if (key == KeyEvent.KEYCODE_BUTTON_THUMBR) thumbRight = down;
        if (game && first && thumbLeft && thumbRight &&
            (key == KeyEvent.KEYCODE_BUTTON_THUMBL || key == KeyEvent.KEYCODE_BUTTON_THUMBR)) {
            device = e.getDeviceId();
            try { freeCamToggle(); } catch (UnsatisfiedLinkError unavailable) { /* no free camera without the game library */ }
            schedule();
            return true;
        }
        if (flying() && key != KeyEvent.KEYCODE_BUTTON_B) {
            if (first && (key == KeyEvent.KEYCODE_BUTTON_X || key == KeyEvent.KEYCODE_BUTTON_Y)) {
                try { freeCamFollow(key == KeyEvent.KEYCODE_BUTTON_Y); } catch (UnsatisfiedLinkError unavailable) { /* older game library */ }
            }
            if (key == KeyEvent.KEYCODE_BUTTON_A) flyFast = down;
            device = e.getDeviceId();
            schedule();
            return true;
        }
        int direct = key == KeyEvent.KEYCODE_BUTTON_X ? BTN_X : key == KeyEvent.KEYCODE_BUTTON_L1 ? BTN_LB
            : key == KeyEvent.KEYCODE_BUTTON_R1 ? BTN_RB : key == KeyEvent.KEYCODE_BUTTON_THUMBL ? BTN_L3
            : key == KeyEvent.KEYCODE_BUTTON_THUMBR ? BTN_R3 : 0;
        if (direct != 0) {
            if (!game) return false;
            device = e.getDeviceId();
            if (first && !overGamePage()) command(direct);
            return true;
        }
        switch (key) {
        case KeyEvent.KEYCODE_BUTTON_A:
            // Once the ring has faded, A belongs to a dialog's button or the field's prompt when the game has one.
            // A ring that never fades (the setting) is always where A taps.
            if (first) {
                readState();
                confirming = game && canConfirm && !contact[1] && !overGamePage() && !visible;
                if (confirming) command(BTN_A);
            }
            if (confirming) { if (!down) confirming = false; break; }
            if (!finger && bounds()) {
                parked = false;
                showCursor();
                if (first) change(1, true, px, py);
                else if (!down) change(1, false, px, py);
            }
            break;
        case KeyEvent.KEYCODE_BUTTON_B:
            if (first) {
                readState();
                // The pop-up over an item has no Back of its own: B closes it, and only it.
                if (game && popover && !overGamePage()) command(BTN_B | HOST_BACK);
                else if (game && battle && state[7] != 0 && !overGamePage()) command(BTN_B); // Dodge
                else back.run();
            }
            break;
        case KeyEvent.KEYCODE_BUTTON_Y:
            if (first && !overGamePage()) command(BTN_Y);
            break;
        case KeyEvent.KEYCODE_DPAD_LEFT: case KeyEvent.KEYCODE_DPAD_RIGHT:
        case KeyEvent.KEYCODE_DPAD_UP: case KeyEvent.KEYCODE_DPAD_DOWN:
            int mask = 1 << (key - KeyEvent.KEYCODE_DPAD_UP);
            arrows = down ? arrows | mask : arrows & ~mask;
            schedule();
            break;
        default: return false;
        }
        device = e.getDeviceId();
        return true;
    }
    boolean motion(MotionEvent e) {
        if (!e.isFromSource(InputDevice.SOURCE_JOYSTICK) || e.getActionMasked() != MotionEvent.ACTION_MOVE ||
            !controller(e)) return false;
        device = e.getDeviceId();
        lx = e.getAxisValue(MotionEvent.AXIS_X); ly = e.getAxisValue(MotionEvent.AXIS_Y);
        boolean z = e.getDevice().getMotionRange(MotionEvent.AXIS_Z, e.getSource()) != null;
        rx = e.getAxisValue(z ? MotionEvent.AXIS_Z : MotionEvent.AXIS_RX);
        ry = e.getAxisValue(z ? MotionEvent.AXIS_RZ : MotionEvent.AXIS_RY);
        float left = gain(lx, ly, Math.min(.9f, .24f * deadZone)), right = gain(rx, ry, Math.min(.9f, .265f * deadZone));
        lx *= left; ly *= left; rx *= right; ry *= right;
        hx = e.getAxisValue(MotionEvent.AXIS_HAT_X); hy = e.getAxisValue(MotionEvent.AXIS_HAT_Y);
        if (game) try {
            // Controllers report a trigger on one of two axes each.
            float lt = Math.max(e.getAxisValue(MotionEvent.AXIS_LTRIGGER), e.getAxisValue(MotionEvent.AXIS_BRAKE));
            float rt = Math.max(e.getAxisValue(MotionEvent.AXIS_RTRIGGER), e.getAxisValue(MotionEvent.AXIS_GAS));
            leftTrigger = lt; rightTrigger = rt;
            boolean flown = flying();
            if (trigger(triggers, 0, lt) && !flown && !overGamePage()) command(BTN_LT);
            if (trigger(triggers, 1, rt) && !flown && !overGamePage()) command(BTN_RT);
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
            if (device >= 0) schedule();
        }
    }
    private void reset() {
        cancelTouches();
        if (device >= 0) command(0);
        Choreographer.getInstance().removeFrameCallback(this);
        scheduled = false; lastFrame = 0;
        arrows = 0; lx = ly = rx = ry = hx = hy = 0; device = -1;
        walk(false);
        padUp = padRight = padLeft = parked = false; triggers[0] = triggers[1] = 1; markX = markY = Float.NaN;
        hideCursor();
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
        if (focused && flying()) {
            // The controller flies the camera: no ring, no walking finger. Android's sticks count downward.
            cancelTouches();
            float seconds = lastFrame == 0 ? 1f/60 : Math.min(.05f, (time - lastFrame) * 1e-9f);
            lastFrame = time;
            try { freeCamPad(lx, -ly, rx, -ry, leftTrigger, rightTrigger, flyFast, seconds); } catch (UnsatisfiedLinkError unavailable) { return; }
            // Once more with everything at rest, so the camera stops; then only when the controller moves again.
            if (lx != 0 || ly != 0 || rx != 0 || ry != 0 || leftTrigger > 0 || rightTrigger > 0 || flyFast) schedule();
            else lastFrame = 0;
            return;
        }
        flyFast = false;
        if (game && device >= 0 && !glancing) { glancing = true; root.postDelayed(glance, 500); }
        if (!focused || finger || !bounds()) { lastFrame = 0; return; }
        float dt = lastFrame == 0 ? 1f/60 : Math.min(.05f, (time - lastFrame) * 1e-9f);
        lastFrame = time;
        readState();
        if (rx != 0 || ry != 0) {
            px = Math.max(0, Math.min(width - 1, px + rx * height * dt * cursorSpeed));
            py = Math.max(0, Math.min(height - 1, py + ry * height * dt * cursorSpeed));
            parked = false;
            showCursor();
            if (contact[1]) drag(1, px, py);
        } else if (battle && state[1] != 0 && !contact[1] && !overGamePage()) {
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
        float dx = ((arrows & 8) != 0 ? 1 : 0) - ((arrows & 4) != 0 ? 1 : 0);
        float dy = ((arrows & 2) != 0 ? 1 : 0) - ((arrows & 1) != 0 ? 1 : 0);
        if (dx == 0 && dy == 0) { dx = hx; dy = hy; }
        if (battle && !overGamePage()) {
            // Auto (up), speed (right), and the first skill in real-time battles (left).
            boolean up = dy < -.5f, right = dx > .5f, left = dx < -.5f;
            if (up && !padUp) command(BTN_DPAD_UP);
            if (right && !padRight) command(BTN_DPAD_RIGHT);
            if (left && !padLeft && state[7] != 0) command(BTN_DPAD_LEFT);
            padUp = up; padRight = right; padLeft = left;
            dx = dy = 0;
        } else padUp = padRight = padLeft = false;
        if (dx == 0 && dy == 0) { dx = lx; dy = ly; }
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
        if (rx != 0 || ry != 0 || dx != 0 || dy != 0 || padUp || padRight || padLeft || watching) schedule();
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
