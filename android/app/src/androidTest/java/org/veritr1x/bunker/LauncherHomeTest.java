package org.veritr1x.bunker;

import android.app.Application;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.SharedPreferences;
import android.content.Intent;
import android.test.InstrumentationTestCase;
import android.test.UiThreadTest;
import android.view.View;
import android.widget.FrameLayout;

import java.io.File;
import java.nio.file.Files;

public final class LauncherHomeTest extends InstrumentationTestCase {
    public void testThemeAcrossLauncherAndArchive() throws Exception {
        Context target = getInstrumentation().getTargetContext();
        File dir = Files.createTempDirectory(target.getCacheDir().toPath(), "display").toFile();
        // Model two processes with different cached legacy preferences but shared files.
        class Host extends ContextWrapper {
            private final String legacy;
            Host(String legacy) { super(target); this.legacy = legacy; }
            @Override public File getFilesDir() { return dir; }
            @Override public SharedPreferences getSharedPreferences(String name, int flags) {
                return super.getSharedPreferences(legacy, flags);
            }
        }
        Context launcher = new Host("test_launcher_look"), archive = new Host("test_archive_look");
        try {
            launcher.getSharedPreferences("", 0).edit().putString("display", "dark").commit();
            assertTrue(Look.of(launcher).dark);
            Look.display(archive, "light");
            assertFalse(Look.of(launcher).dark);
            Look.display(launcher, "dark");
            assertTrue(Look.of(archive).dark);
            Look.display(archive, "invalid");
            assertEquals("dark", Look.display(launcher));
            Look.display(launcher, "system");
            assertEquals("system", Look.display(archive));
        } finally {
            target.deleteSharedPreferences("test_launcher_look");
            target.deleteSharedPreferences("test_archive_look");
            for (File f : dir.listFiles()) f.delete();
            dir.delete();
        }
    }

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
        home.refresh(true, "", "", false, false, false, false, true, false, false, false, "", "", "", "", "");
        assertEquals("while loading", View.GONE, classic.getVisibility());
        View rotated = new View(host);
        home.replaceClassicPage(rotated);
        assertEquals("after rotation", View.GONE, rotated.getVisibility());
        home.clear();
        assertEquals("while stopped", View.GONE, rotated.getVisibility());
        home.refresh(true, "Starting", "", true, true, false, false, false, false, false, false, "", "", "", "", "");
        assertEquals("while the server starts", View.GONE, rotated.getVisibility());
        home.reload();
        assertEquals("after an import", View.GONE, rotated.getVisibility());
        home.refresh(false, "", "", false, false, false, false, true, false, false, false, "", "", "", "", "");
        assertEquals("native fallback", View.VISIBLE, rotated.getVisibility());
    }
}
