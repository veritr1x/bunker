package org.veritr1x.bunker;

import android.app.ActivityManager;
import android.content.Context;
import android.content.Intent;
import android.hardware.display.DeviceProductInfo;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.view.Display;

/**
 * The second display of a two-screen handheld (an AYN Thor's lower panel), where the second screen opens
 * (SecondScreenActivity). The player's choice, in the launcher's menu:
 * "auto" (the default) takes only a display Android says is built into the device, so a phone plugged into a
 * television keeps its mirrored game; "on" takes any second display that accepts activities; "off" takes none.
 */
final class SecondDisplay {
    private SecondDisplay() {}

    static String mode(Context c) {
        String mode = c.getSharedPreferences("lunar_look", Context.MODE_PRIVATE).getString("second", "auto");
        return "on".equals(mode) || "off".equals(mode) ? mode : "auto";
    }

    static void mode(Context c, String mode) {
        c.getSharedPreferences("lunar_look", Context.MODE_PRIVATE).edit().putString("second", mode).apply();
    }

    /** Whether the device has a display beside its own at all: the launcher shows the choice only then. */
    static boolean any(Context c) {
        return c.getSystemService(DisplayManager.class).getDisplays().length > 1;
    }

    /**
     * The display to use, or -1. sinks: each display's DeviceProductInfo connection type, or -1 when Android
     * gives none; allowed: whether Android lets this app start an activity there.
     */
    static int pick(String mode, int[] ids, int[] sinks, boolean[] allowed) {
        if (!"auto".equals(mode) && !"on".equals(mode)) return -1;
        for (int i = 0; i < ids.length; i++) {
            if (!allowed[i]) continue;
            if ("on".equals(mode) || sinks[i] == DeviceProductInfo.CONNECTION_TO_SINK_BUILT_IN) return ids[i];
        }
        return -1;
    }

    /** Whether a process of that importance is on a screen now. The second screen gives the game its focus back
     *  only then: a game the player left for another app stays behind it. */
    static boolean inFront(int importance) { return importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_VISIBLE; }

    /** The display the second screen opens on now, or -1. */
    static int find(Context c) {
        String mode = mode(c);
        // Android 10 is the first that says whether an app may open on a display.
        if ("off".equals(mode) || Build.VERSION.SDK_INT < 29) return -1;
        Display[] displays = c.getSystemService(DisplayManager.class).getDisplays();
        int[] ids = new int[displays.length], sinks = new int[displays.length];
        boolean[] allowed = new boolean[displays.length];
        ActivityManager manager = c.getSystemService(ActivityManager.class);
        Intent intent = new Intent(c, MainActivity.class);
        int count = 0;
        for (Display display : displays) {
            if (display.getDisplayId() == Display.DEFAULT_DISPLAY) continue;
            ids[count] = display.getDisplayId();
            sinks[count] = -1;
            if (Build.VERSION.SDK_INT >= 31) {
                DeviceProductInfo info = display.getDeviceProductInfo();
                if (info != null) sinks[count] = info.getConnectionToSinkType();
            }
            allowed[count] = manager.isActivityStartAllowedOnDisplay(c, display.getDisplayId(), intent);
            count++;
        }
        return pick(mode, java.util.Arrays.copyOf(ids, count), java.util.Arrays.copyOf(sinks, count), java.util.Arrays.copyOf(allowed, count));
    }
}
