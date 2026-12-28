package org.veritr1x.bunker;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.os.PowerManager;
import android.os.Build;
import android.hardware.display.DisplayManager;
import android.os.Bundle;
import android.view.ActionMode;
import android.view.Display;
import android.view.KeyEvent;
import android.view.KeyboardShortcutGroup;
import android.view.Menu;
import android.view.MenuItem;
import android.view.MotionEvent;
import android.view.SearchEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.List;

/**
 * Frame rate, resolution, screen area and texture size chosen in Pod Programs (android_display.py writes
 * tools/display.conf). Unlimited uses the desktop target and asks the window
 * for its fastest refresh mode. Android controls presentation. Applied in the game's
 * process before Unity starts, so
 * a change takes effect the next time the game opens. The outcome is written
 * to tools/display.status for Pod Programs to show. The library also carries
 * the story-event zone fix, so it loads with the game's own settings too.
 */
final class DisplayPatch {
    private DisplayPatch() {}

    static final int UNLIMITED = 1000;  // FRAME_STATS_UNLIMITED in frame_stats.h

    static void apply(Application context) {
        File tools = new File(context.getFilesDir(), "tools");
        File status = new File(tools, "display.status");
        int fps = 0, size = 0, refresh = 0;
        boolean hdr = false;
        boolean full = true;  // the game's own setting leaves a black bar beside the camera
        boolean idle = false, heat = false;  // Idle and heat pacing are opt-in (render_pace.c).
        int effectsOff = 0;  // render_effects.c: 1 shadows, 2 reflections, 4 bloom
        int upscale = 0;  // render_scale.c: 1 FSR 1, 2 SGSR
        int supersample = 0;  // render_supersample.c: percent of the screen's own resolution (150 or 200)
        try {
            for (String line : Files.readAllLines(new File(tools, "display.conf").toPath(), StandardCharsets.UTF_8)) {
                String[] pair = line.split("=", 2);
                if (pair.length != 2) continue;
                String value = pair[1].trim();
                if (pair[0].trim().equals("fps")) {
                    Display.Mode mode = maxMode(context);
                    int screen = mode == null ? 60 : Math.round(mode.getRefreshRate());
                    fps = frameRate(value, screen);
                    // Idle and heat divide the actual update rate, never the Unlimited marker.
                    refresh = fps == UNLIMITED ? screen : fps;
                }
                if (pair[0].trim().equals("resolution")) {
                    size = size(value);
                    supersample = supersample(value);
                }
                if (pair[0].trim().equals("screen")) full = !value.equals("safe");
                if (pair[0].trim().equals("idle")) idle = value.equals("on");
                if (pair[0].trim().equals("heat")) heat = value.equals("on");
                if (value.equals("off")) effectsOff |= effectBit(pair[0].trim());
                if (pair[0].trim().equals("hdr")) hdr = value.equals("on");
                if (pair[0].trim().equals("upscale")) upscale = upscaler(value);
            }
        } catch (Exception missing) {
            // Never chosen: the game's own frame rate and resolution, on the full screen.
        }
        // The upscaler stretches a picture smaller than the screen; it would take the larger one's size for the screen's.
        if (supersample != 0) upscale = 0;
        // The story-event fix (display_patch.c) applies even with the game's own settings.
        String result;
        try {
            System.loadLibrary("bunkerdisplay");
            String server = RemoteServer.host(context);
            localStoryRoot(server.isEmpty() ? tools.getPath() : server.contains("~") ? ":paired:" + new File(context.getFilesDir(),"saves/shared-mods").getPath() : "");
            titleMarker(new File(context.getFilesDir(), "saves/title.now").getPath());  // FilesStore.data: Lunar Tear writes it
            battleModsPath(new File(context.getFilesDir(), "saves/battle_mods.conf").getPath());  // battle_mods.c: beside the saves
            // battle_live.c: the second screen's marker (SecondScreenActivity.marker) and the live battle values it reads
            battleLivePaths(new File(context.getFilesDir(), "saves/second.on").getPath(), new File(context.getFilesDir(), "saves/battle.now").getPath());
            // map_live.c: the same marker, and the player's place the second screen's map reads
            mapLivePaths(new File(context.getFilesDir(), "saves/second.on").getPath(), new File(context.getFilesDir(), "saves/map.now").getPath());
            result = apply(fps, refresh, size, idle, heat, effectsOff, upscale, supersample, new File(tools, "display.conf").getPath());
            if (result.isEmpty() && fps > 30 && heat) followHeat(context);
        } catch (Throwable error) {
            result = String.valueOf(error);
        }
        if (!result.isEmpty()) Log.w("Bunker", "Display settings not applied: " + result);
        else if (fps > 0) requestRefreshRate(context, refresh);
        wrapWindows(context, full, hdr && result.isEmpty());
        if (fps == 0 && size == 0) {
            status.delete();  // Pod Programs reports on chosen settings only.
            return;
        }
        try (FileOutputStream out = new FileOutputStream(status)) {
            out.write((result.isEmpty() ? "ok" : "error=" + result).getBytes(StandardCharsets.UTF_8));
        } catch (Exception ignored) {}
    }

    /** Fixed rates and "max" respect the screen. Zero keeps the game's 30. */
    static int frameRate(String value, int screen) {
        if (value.equals("1000")) return UNLIMITED;
        int rate;
        if (value.equals("max")) rate = screen;
        else {
            try { rate = Integer.parseInt(value); } catch (NumberFormatException e) { return 0; }
        }
        rate = Math.min(Math.min(rate, screen), 240);
        return rate > 30 ? rate : 0;
    }

    /** The screen's mode with the highest refresh rate at its current resolution. */
    private static Display.Mode maxMode(Context context) {
        Display display = context.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        if (display == null) return null;
        Display.Mode current = display.getMode(), best = current;
        for (Display.Mode mode : display.getSupportedModes())
            if (mode.getPhysicalWidth() == current.getPhysicalWidth() && mode.getPhysicalHeight() == current.getPhysicalHeight()
                    && mode.getRefreshRate() > best.getRefreshRate()) best = mode;
        return best;
    }

    /** Asks for the refresh mode closest above the game's rate on each of its windows. */
    private static void requestRefreshRate(Application app, int fps) {
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks() {
            @Override public void onActivityCreated(Activity activity, Bundle state) {
                Display display = activity.getWindowManager().getDefaultDisplay();
                Display.Mode current = display.getMode(), chosen = null;
                for (Display.Mode mode : display.getSupportedModes()) {
                    if (mode.getPhysicalWidth() != current.getPhysicalWidth() || mode.getPhysicalHeight() != current.getPhysicalHeight()) continue;
                    if (mode.getRefreshRate() + 0.5f < fps) continue;
                    if (chosen == null || mode.getRefreshRate() < chosen.getRefreshRate()) chosen = mode;
                }
                if (chosen == null) return;
                WindowManager.LayoutParams params = activity.getWindow().getAttributes();
                params.preferredDisplayModeId = chosen.getModeId();
                activity.getWindow().setAttributes(params);
            }
            @Override public void onActivityStarted(Activity activity) {}
            @Override public void onActivityResumed(Activity activity) {}
            // Before the pause starts: the game can take seconds to pause, and
            // its focus can come back before onActivityPaused would run.
            @Override public void onActivityPrePaused(Activity activity) {
                AudioResume.install();
                AudioResume.paused();
            }
            @Override public void onActivityPaused(Activity activity) {
                // Android 9 has no onActivityPrePaused.
                AudioResume.install();
                AudioResume.paused();
            }
            @Override public void onActivityStopped(Activity activity) {}
            @Override public void onActivitySaveInstanceState(Activity activity, Bundle out) {}
            @Override public void onActivityDestroyed(Activity activity) {}
        });
    }

    /**
     * Wraps the callback of each of the game's windows, for the keyboard
     * controls (Keyboard) and, when full is set, the screen area.
     *
     * The game was built without Unity's "render outside safe area", so in
     * landscape Android leaves the camera cutout's whole edge black. Drawing
     * there is a window setting, and Unity sets it back from its own setting
     * once it starts, through Window.setAttributes. Every such change passes
     * through the window's callback with the window's own attributes, so the
     * callback restores short edges before the change reaches the screen.
     */
    private static void wrapWindows(Application app, boolean full, boolean hdr) {
        app.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks() {
            @Override public void onActivityCreated(Activity activity, Bundle state) {}
            @Override public void onActivityStarted(Activity activity) {
                Window window = activity.getWindow();
                if (window.getCallback() instanceof GameWindow) return;
                window.setCallback(new GameWindow(window.getCallback(), activity, full));
                if (full) window.setAttributes(window.getAttributes());
                if (hdr && Build.VERSION.SDK_INT >= 29) SceneOutput.watch(activity);
            }
            @Override public void onActivityResumed(Activity activity) {}
            // Before the pause starts: the game can take seconds to pause, and
            // its focus can come back before onActivityPaused would run.
            @Override public void onActivityPrePaused(Activity activity) {
                AudioResume.install();
                AudioResume.paused();
            }
            @Override public void onActivityPaused(Activity activity) {
                // Android 9 has no onActivityPrePaused.
                AudioResume.install();
                AudioResume.paused();
            }
            @Override public void onActivityStopped(Activity activity) {}
            @Override public void onActivitySaveInstanceState(Activity activity, Bundle out) {}
            @Override public void onActivityDestroyed(Activity activity) {}
        });
    }

    static void controlDialog(Activity activity, android.app.Dialog dialog) {
        Window window = dialog.getWindow();
        Window.Callback base = window.getCallback();
        PadInput pad = new PadInput(activity, window, base, false, dialog::onBackPressed, dialog::onBackPressed);
        window.setCallback(new GameWindow(base, false, null, pad));
    }

    /** Wrap the foreground window so dialogs receive their own pointer and controller focus. */
    private static final class GameWindow implements Window.Callback {
        private final Window.Callback base;
        private final boolean shortEdges;
        private final Keyboard keyboard;
        private final PadInput pad;
        GameWindow(Window.Callback base, Activity activity, boolean shortEdges) {
            this(base, shortEdges, new Keyboard(activity, base),
                new PadInput(activity, activity.getWindow(), base, true, GameProcessProvider::openBunker, () -> {
                long now = android.os.SystemClock.uptimeMillis();
                base.dispatchKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_BACK, 0));
                base.dispatchKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, KeyEvent.KEYCODE_BACK, 0));
            }));
        }
        GameWindow(Window.Callback base, boolean shortEdges, Keyboard keyboard, PadInput pad) {
            this.base = base;
            this.shortEdges = shortEdges;
            this.keyboard = keyboard;
            this.pad = pad;
        }

        @Override public void onWindowAttributesChanged(WindowManager.LayoutParams attrs) {
            if (shortEdges) attrs.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            base.onWindowAttributesChanged(attrs);
        }
        @Override public boolean dispatchKeyEvent(KeyEvent event) {
            if (pad.key(event)) return true;
            // Keep the emulator's synthetic key fallback and the launcher shortcut.
            if (keyboard != null && (event.getDeviceId() < 0 || event.isCtrlPressed()) && keyboard.handle(event)) return true;
            return base.dispatchKeyEvent(event);
        }
        @Override public boolean dispatchKeyShortcutEvent(KeyEvent event) { return base.dispatchKeyShortcutEvent(event); }
        @Override public boolean dispatchTouchEvent(MotionEvent event) { pad.physicalTouch(event); return base.dispatchTouchEvent(event); }
        @Override public boolean dispatchTrackballEvent(MotionEvent event) { return base.dispatchTrackballEvent(event); }
        @Override public boolean dispatchGenericMotionEvent(MotionEvent event) { return pad.motion(event) || base.dispatchGenericMotionEvent(event); }
        @Override public boolean dispatchPopulateAccessibilityEvent(AccessibilityEvent event) { return base.dispatchPopulateAccessibilityEvent(event); }
        @Override public View onCreatePanelView(int feature) { return base.onCreatePanelView(feature); }
        @Override public boolean onCreatePanelMenu(int feature, Menu menu) { return base.onCreatePanelMenu(feature, menu); }
        @Override public boolean onPreparePanel(int feature, View view, Menu menu) { return base.onPreparePanel(feature, view, menu); }
        @Override public boolean onMenuOpened(int feature, Menu menu) { return base.onMenuOpened(feature, menu); }
        @Override public boolean onMenuItemSelected(int feature, MenuItem item) { return base.onMenuItemSelected(feature, item); }
        @Override public void onContentChanged() { base.onContentChanged(); }
        @Override public void onWindowFocusChanged(boolean focused) {
            pad.focus(focused);
            if (keyboard != null && !focused) keyboard.release();
            if (keyboard != null && focused) {
                HostKeys.attach(pad);
                AudioResume.install();
            }
            base.onWindowFocusChanged(focused);
        }
        @Override public void onAttachedToWindow() { base.onAttachedToWindow(); }
        @Override public void onDetachedFromWindow() { pad.focus(false); base.onDetachedFromWindow(); }
        @Override public void onPanelClosed(int feature, Menu menu) { base.onPanelClosed(feature, menu); }
        @Override public boolean onSearchRequested() { return base.onSearchRequested(); }
        @Override public boolean onSearchRequested(SearchEvent event) { return base.onSearchRequested(event); }
        @Override public ActionMode onWindowStartingActionMode(ActionMode.Callback callback) { return base.onWindowStartingActionMode(callback); }
        @Override public ActionMode onWindowStartingActionMode(ActionMode.Callback callback, int type) { return base.onWindowStartingActionMode(callback, type); }
        @Override public void onActionModeStarted(ActionMode mode) { base.onActionModeStarted(mode); }
        @Override public void onActionModeFinished(ActionMode mode) { base.onActionModeFinished(mode); }
        @Override public void onProvideKeyboardShortcuts(List<KeyboardShortcutGroup> data, Menu menu, int device) { base.onProvideKeyboardShortcuts(data, menu, device); }
        @Override public void onPointerCaptureChanged(boolean captured) { base.onPointerCaptureChanged(captured); }
    }

    /** RenderTargetSize: H540 3, H640 4, FullHD 6, WQHD 7, DeviceMax 8; 0 keeps the game's presets (HD, 5). */
    private static int size(String name) {
        switch (name) {
            case "540": return 3;
            case "640": return 4;
            case "1080": return 6;
            case "1440": return 7;
            case "native": case "native150": case "native200": return 8;
            default: return 0;
        }
    }

    /** Above the screen's own resolution (render_supersample.c): the percent of it to draw at, or 0. */
    private static int supersample(String name) {
        switch (name) {
            case "native150": return 150;
            case "native200": return 200;
            default: return 0;
        }
    }

    /**
     * Unity's command line for the game, from the texture size chosen in Pod Programs, or null.
     * Unity's boot setting texture-mipmap-skip-level leaves out that many of the largest mipmap
     * levels of every texture that has them (menus have none), from the first texture loaded:
     * half (1) or quarter (2) size. The game's player activity reads the "unity" extra.
     */
    static String unityArguments(Context context) {
        try {
            for (String line : Files.readAllLines(new File(new File(context.getFilesDir(), "tools"), "display.conf").toPath(), StandardCharsets.UTF_8)) {
                String[] pair = line.split("=", 2);
                if (pair.length != 2 || !pair[0].trim().equals("textures")) continue;
                switch (pair[1].trim()) {
                    case "half": return "-texture-mipmap-skip-level 1";
                    case "quarter": return "-texture-mipmap-skip-level 2";
                    default: return null;
                }
            }
        } catch (Exception missing) {}
        return null;
    }

    private static native String apply(int fps, int refresh, int size, boolean idle, boolean heat, int effectsOff, int upscale, int supersample, String displayPath);

    /** render_scale.h's upscaler for display.conf's upscale value; 0 is plain stretching. */
    static int upscaler(String value) {
        switch (value) {
            case "fsr": return 1;
            case "sgsr": return 2;
            default: return 0;
        }
    }

    /** render_effects.h's bit for an effect switch in display.conf, or 0. */
    static int effectBit(String name) {
        switch (name) {
            case "shadows": return 1;
            case "reflections": return 2;
            case "bloom": return 4;
            default: return 0;
        }
    }
    private static native void thermal(int level);
    /** title_now.c: the marker Lunar Tear writes when the game should go back to its title screen. */
    private static native void titleMarker(String path);
    /** battle_mods.c: the Arena battle mods' settings file (battle_mods.conf, beside the saves). */
    private static native void localStoryRoot(String path);
    private static native void battleModsPath(String path);
    private static native void battleLivePaths(String marker, String target);
    private static native void mapLivePaths(String marker, String target);

    /** Hands the device's heat to render_pace.c as it changes (Android 10 and later). */
    private static void followHeat(Application context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return;
        PowerManager power = context.getSystemService(PowerManager.class);
        if (power == null) return;
        thermal(thermalLevel(power.getCurrentThermalStatus()));
        power.addThermalStatusListener(context.getMainExecutor(), status -> thermal(thermalLevel(status)));
    }

    /** PowerManager's thermal status as render_pace.c's levels: 0 none, 1 light, 2 moderate, 3 severe or worse. */
    static int thermalLevel(int status) {
        return Math.max(0, Math.min(status, 3));
    }
}
