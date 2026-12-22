package org.veritr1x.bunker;

import android.app.Activity;
import android.app.Application;
import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Runs in the game's own process before the game starts (providers are created
 * at process start). It serves no data. It:
 * - lets the game start without Google Play services (see NoPlayServices);
 * - applies the frame rate and resolution chosen in Pod Programs (see DisplayPatch);
 * - sends the game's loopback requests past any phone proxy (see LoopbackProxy);
 * - clears the game's day markers after Pod Programs moved its clock back (see ClientDays);
 * - opens the launcher from the game's own Bunker button (openBunker, bunker_button.c);
 * - makes sure the local server is running when the game opens. The launcher
 *   starts the server before the game, but Android can also reopen the game
 *   directly, for example from Recent apps after an update or after the server
 *   was stopped. The game then waits on a black screen after the logo. In that
 *   case the launcher is opened instead: it starts the server and the game.
 */
public final class GameProcessProvider extends ContentProvider {
    private static Application app;

    @Override public boolean onCreate() {
        LoopbackProxy.install();
        Application app = (Application) getContext().getApplicationContext();
        GameProcessProvider.app = app;
        NoPlayServices.install(app);
        DisplayPatch.apply(app);
        refreshGameCodeAfterUpdate(app);
        forgetListOnPortChange(app);
        forgetClientDaysAfterClockChange(app);
        dropEmptyCachedAssets(app);
        String game = gameActivity(app);
        if (game != null) app.registerActivityLifecycleCallbacks(new ServerCheck(game, Ports.assets(app)));
        keepServerWithGame(app);
        return true;
    }

    /**
     * The server runs in the launcher's process (:lunar_server) as a foreground
     * service, which Android ranks below the game on screen. When memory runs
     * short (an emulator given little RAM, a phone with heavy apps open), it
     * killed the server first while the game played on, and the game could
     * only show "connection failed" from then on (killed for low memory,
     * importance 125, in a player's log). Bound with BIND_IMPORTANT, the
     * server's process ranks with the game while the game is in front, so it
     * is not ended before the game it serves.
     *
     * Not BIND_AUTO_CREATE: the binding neither starts the service nor keeps
     * it from stopping; it applies whenever the service runs, also after it
     * is started again.
     *
     * If Android still ends the server's process (memory runs out even for
     * the game's own rank), the game starts the server again at once: Android's
     * own restart of the service (START_REDELIVER_INTENT) waits behind every
     * other service it restarts, minutes after a memory shortage. A server
     * stopped on purpose leaves its process running, and is left stopped.
     */
    private static void keepServerWithGame(Application app) {
        android.content.ServiceConnection connection = new android.content.ServiceConnection() {
            @Override public void onServiceConnected(android.content.ComponentName name, android.os.IBinder binder) {}
            @Override public void onServiceDisconnected(android.content.ComponentName name) {
                // Android notes the process's end a moment after the binder's.
                new Handler(Looper.getMainLooper()).postDelayed(() -> restartEndedServer(app), 1000);
            }
            /** The service was stopped and destroyed: bind again, for the next time it starts. */
            @Override public void onBindingDied(android.content.ComponentName name) {
                try { app.unbindService(this); } catch (RuntimeException ignored) {}
                keepServerWithGame(app);
            }
        };
        try {
            app.bindService(new Intent(app, ServerService.class), connection, android.content.Context.BIND_IMPORTANT);
        } catch (RuntimeException e) {
            android.util.Log.w("Bunker", "could not bind the server to the game", e);
        }
    }

    /** After the server's service went away: starts it again if its process was ended, not stopped. */
    private static void restartEndedServer(Application app) {
        String server = app.getPackageName() + ":lunar_server";
        java.util.List<android.app.ActivityManager.RunningAppProcessInfo> processes =
            app.getSystemService(android.app.ActivityManager.class).getRunningAppProcesses();
        if (processes != null) for (android.app.ActivityManager.RunningAppProcessInfo p : processes)
            if (p.uid == android.os.Process.myUid() && p.processName.equals(server)) return;
        android.util.Log.w("Bunker", "the server's process was ended while the game ran; starting the server again");
        try {
            app.startForegroundService(new Intent(app, ServerService.class).setAction(ServerService.START));
        } catch (RuntimeException e) {
            // Android 12+ refuses while the game is not in front; Android's own restart follows later.
            android.util.Log.w("Bunker", "could not start the server again", e);
        }
    }

    /**
     * Unity extracts the game's code data (il2cpp/Metadata/global-metadata.dat)
     * to external storage on first launch and re-extracts only when the Unity
     * version changes, which our updates never do. Without this, an update's
     * patched addresses (for example a new --port-offset) would be ignored and
     * the game would keep using the first install's copy. Deleting the copy
     * after each install or update makes Unity extract the current one.
     */
    private static void refreshGameCodeAfterUpdate(Application app) {
        try {
            long installed = app.getPackageManager().getPackageInfo(app.getPackageName(), 0).lastUpdateTime;
            android.content.SharedPreferences prefs = app.getSharedPreferences("lunar_ports", android.content.Context.MODE_PRIVATE);
            if (prefs.getLong("installed", 0) == installed) return;
            java.io.File external = app.getExternalFilesDir(null);
            if (external != null) delete(new java.io.File(external, "il2cpp"));
            prefs.edit().putLong("installed", installed).commit();
        } catch (PackageManager.NameNotFoundException ignored) {}
    }

    /**
     * The game caches its asset list with the server's address written into it,
     * and keeps that copy while the list's revision is unchanged. After a build
     * with different ports (--port-offset), it would keep asking the old port.
     * Deleting the cached list (files/octo/pdb) makes it download the list again;
     * the downloaded asset files themselves are kept.
     */
    private static void forgetListOnPortChange(Application app) {
        android.content.SharedPreferences prefs = app.getSharedPreferences("lunar_ports", android.content.Context.MODE_PRIVATE);
        int offset = Ports.offset(app);
        if (prefs.getInt("offset", 0) == offset) return;
        delete(new java.io.File(app.getFilesDir(), "octo/pdb"));
        prefs.edit().putInt("offset", offset).commit();
    }

    /**
     * When Pod Programs moves the game's clock back (the calendar turned off,
     * "Show original dates" switched on, a new loop with it on), it leaves
     * client-days.reset beside the save and closes the game if it runs (it
     * keeps them in memory too, android_runtime.CLOSES). They are cleared
     * here, before it starts again.
     */
    private static void forgetClientDaysAfterClockChange(Application app) {
        java.io.File reset = new java.io.File(FilesStore.data(app), ClientDays.RESET_FILE);
        if (!reset.exists()) return;
        android.content.SharedPreferences.Editor game = app.getSharedPreferences(app.getPackageName() + ".v2.playerprefs", android.content.Context.MODE_PRIVATE).edit();
        for (String key : ClientDays.KEYS) game.remove(key);
        if (game.commit() && reset.delete())
            android.util.Log.i("Bunker", "the clock went back: cleared the game's day markers");
    }

    /**
     * The game creates a downloaded asset's file before writing it. If the game
     * is killed in between, the empty file stays in the cache and the game keeps
     * using it: the image never appears (empty gem and item icons) and the sound
     * never plays. No asset is empty, so each folder
     * (files/octo/v1/{app}/{bucket}/{object}) holding an empty file is deleted
     * and the game downloads that asset again.
     *
     * This runs while Android starts the game's process, which it kills if
     * that takes too long (about 10 seconds): sizes are read without following
     * links (a cached file may be a link to the server's copy on slower shared
     * storage, and a link is never a half-written download), and the check
     * stops after 3 seconds on a very large cache.
     */
    private static void dropEmptyCachedAssets(Application app) {
        java.io.File[] apps = new java.io.File(app.getFilesDir(), "octo/v1").listFiles();
        if (apps == null) return;
        long deadline = android.os.SystemClock.elapsedRealtime() + 3000;
        for (java.io.File appDir : apps) {
            java.io.File[] buckets = appDir.listFiles();
            if (buckets == null) continue;
            for (java.io.File bucket : buckets) {
                java.io.File[] objects = bucket.listFiles();
                if (objects == null) continue;
                if (android.os.SystemClock.elapsedRealtime() > deadline) {
                    android.util.Log.w("Bunker", "empty cached asset check stopped at " + bucket);
                    return;
                }
                for (java.io.File object : objects) {
                    java.io.File[] files = object.listFiles();
                    if (files == null) continue;
                    for (java.io.File file : files) {
                        if (!file.getName().equals(".meta") && isEmptyFile(file)) {
                            android.util.Log.w("Bunker", "dropping empty cached asset " + object.getName());
                            delete(object);
                            break;
                        }
                    }
                }
            }
        }
    }

    private static boolean isEmptyFile(java.io.File file) {
        try {
            java.nio.file.attribute.BasicFileAttributes a = java.nio.file.Files.readAttributes(file.toPath(),
                java.nio.file.attribute.BasicFileAttributes.class, java.nio.file.LinkOption.NOFOLLOW_LINKS);
            return a.isRegularFile() && a.size() == 0;
        } catch (java.io.IOException e) {
            return false;
        }
    }

    private static void delete(java.io.File file) {
        java.io.File[] children = file.listFiles();
        if (children != null) for (java.io.File child : children) delete(child);
        file.delete();
    }

    /**
     * The game's top-row Bunker button (bunker_button.c, from Unity's thread):
     * the launcher comes forward as from the app icon's "Bunker" shortcut,
     * without starting the game again (manage).
     */
    static void openBunker() {
        if (app == null) return;
        // With a second screen the Bunker is its third tab, and the game is not covered.
        if (SecondDisplay.find(app) != -1) { SecondScreenActivity.open(app, "bunker"); return; }
        app.startActivity(new Intent(app, MainActivity.class).setAction(Intent.ACTION_VIEW).putExtra("manage", true).putExtra("fromGame", true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
    }

    private static String gameActivity(Application app) {
        try {
            Bundle meta = app.getPackageManager().getApplicationInfo(app.getPackageName(), PackageManager.GET_META_DATA).metaData;
            return meta == null ? null : meta.getString("org.veritr1x.bunker.GAME_ACTIVITY");
        } catch (PackageManager.NameNotFoundException e) {
            return null;
        }
    }

    /** Sends the player to the launcher when the game opens without its server. */
    private static final class ServerCheck implements Application.ActivityLifecycleCallbacks {
        private final String game;
        private final int assetsPort;
        ServerCheck(String game, int assetsPort) { this.game = game; this.assetsPort = assetsPort; }

        @Override public void onActivityCreated(Activity activity, Bundle state) {
            if (!activity.getClass().getName().equals(game)) return;
            Handler main = new Handler(Looper.getMainLooper());
            // Network calls are not allowed on the main thread.
            new Thread(() -> {
                if (serverAnswers()) return;
                main.post(() -> {
                    if (activity.isFinishing()) return;
                    // The launcher shares the game's task; clearing it replaces the
                    // game with the launcher, which then starts the server and the game.
                    activity.startActivity(new Intent(activity, MainActivity.class)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
                });
            }, "lunar-server-check").start();
        }

        /** True when this app's server, not another program on the port, answers. */
        private boolean serverAnswers() {
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) new URL("http://127.0.0.1:" + assetsPort + "/companion/health").openConnection();
                connection.setConnectTimeout(1500);
                connection.setReadTimeout(1500);
                try (InputStream in = connection.getInputStream()) {
                    byte[] body = new byte[256];
                    int n = in.read(body);
                    return n > 0 && new String(body, 0, n, "UTF-8").contains("\"service\":\"lunar-tear\"");
                }
            } catch (Exception e) {
                return false;
            } finally {
                if (connection != null) connection.disconnect();
            }
        }

        @Override public void onActivityStarted(Activity activity) {}
        @Override public void onActivityResumed(Activity activity) {
            // Unity installs its surface after Activity.onCreate.
            if (activity.getClass().getName().equals(game)) GameFilter.attach(activity);
        }
        @Override public void onActivityPaused(Activity activity) {}
        @Override public void onActivityStopped(Activity activity) {}
        @Override public void onActivitySaveInstanceState(Activity activity, Bundle out) {}
        @Override public void onActivityDestroyed(Activity activity) {}
    }

    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) { return null; }
    @Override public String getType(Uri uri) { return null; }
    @Override public Uri insert(Uri uri, ContentValues values) { return null; }
    @Override public int delete(Uri uri, String selection, String[] args) { return 0; }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] args) { return 0; }
}
