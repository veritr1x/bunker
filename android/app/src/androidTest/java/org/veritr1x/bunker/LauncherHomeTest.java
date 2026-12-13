package org.veritr1x.bunker;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.test.InstrumentationTestCase;
import android.test.UiThreadTest;
import android.view.View;
import android.widget.FrameLayout;

public final class LauncherHomeTest extends InstrumentationTestCase {
    @UiThreadTest
    public void testClassicPageOnlyAppearsWhenRequested() throws Exception {
        Context context = getInstrumentation().getTargetContext();
        Intent intent = new Intent(context, MainActivity.class);
        MainActivity host = (MainActivity) getInstrumentation().newActivity(MainActivity.class,
            context, null, (Application) context.getApplicationContext(), intent,
            context.getPackageManager().getActivityInfo(intent.getComponent(), 0),
            "Bunker", null, null, null);
        FrameLayout frame = new FrameLayout(host);
        View classic = new View(host);
        frame.addView(classic);
        LauncherHome home = new LauncherHome(host, frame, classic, Look.of(host), action -> {});
        assertEquals("before the first resume", View.GONE, classic.getVisibility());
        home.showClassic();
        assertEquals(View.VISIBLE, classic.getVisibility());

        // Hold the UI thread for this turn so the snapshot cannot finish mounting.
        home.refresh(true, false, false, false, false, true, false, false, false, "", "", "", "", "");
        assertEquals("while loading", View.GONE, classic.getVisibility());
        View rotated = new View(host);
        home.replaceClassicPage(rotated);
        assertEquals("after rotation", View.GONE, rotated.getVisibility());
        home.clear();
        assertEquals("while stopped", View.GONE, rotated.getVisibility());
        home.refresh(false, false, false, false, false, true, false, false, false, "", "", "", "", "");
        assertEquals("native fallback", View.VISIBLE, rotated.getVisibility());
    }
}
