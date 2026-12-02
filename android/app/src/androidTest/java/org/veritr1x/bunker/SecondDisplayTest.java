package org.veritr1x.bunker;

import android.hardware.display.DeviceProductInfo;
import junit.framework.TestCase;

public final class SecondDisplayTest extends TestCase {
    private static final int BUILT_IN = DeviceProductInfo.CONNECTION_TO_SINK_BUILT_IN;
    private static final int DIRECT = DeviceProductInfo.CONNECTION_TO_SINK_DIRECT;

    private static int pick(String mode, int[] ids, int[] sinks, boolean[] allowed) {
        return SecondDisplay.pick(mode, ids, sinks, allowed);
    }

    public void testTheGameIsInFrontWhenForegroundOrVisible() {
        assertTrue(SecondDisplay.inFront(android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND));
        assertTrue(SecondDisplay.inFront(android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_VISIBLE));
    }

    public void testTheGameIsNotInFrontBehindAnotherApp() {
        assertFalse(SecondDisplay.inFront(android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_SERVICE));
        assertFalse(SecondDisplay.inFront(android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_CACHED));
        assertFalse(SecondDisplay.inFront(android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_GONE));
    }

    public void testAutoTakesABuiltInSecondDisplay() {
        assertEquals(7, pick("auto", new int[]{7}, new int[]{BUILT_IN}, new boolean[]{true}));
    }

    public void testAutoLeavesATelevisionAlone() {
        assertEquals(-1, pick("auto", new int[]{7}, new int[]{DIRECT}, new boolean[]{true}));
    }

    public void testAutoLeavesADisplayAndroidCannotDescribe() {
        assertEquals(-1, pick("auto", new int[]{7}, new int[]{-1}, new boolean[]{true}));
    }

    public void testOnTakesAnySecondDisplay() {
        assertEquals(7, pick("on", new int[]{7}, new int[]{-1}, new boolean[]{true}));
    }

    public void testADisplayThatRefusesActivitiesIsNeverTaken() {
        assertEquals(-1, pick("on", new int[]{7}, new int[]{BUILT_IN}, new boolean[]{false}));
    }

    public void testOffTakesNothing() {
        assertEquals(-1, pick("off", new int[]{7}, new int[]{BUILT_IN}, new boolean[]{true}));
    }

    public void testNoSecondDisplay() {
        assertEquals(-1, pick("auto", new int[]{}, new int[]{}, new boolean[]{}));
    }

    public void testAutoSkipsATelevisionForTheBuiltInOne() {
        assertEquals(9, pick("auto", new int[]{7, 9}, new int[]{DIRECT, BUILT_IN}, new boolean[]{true, true}));
    }
}
