package org.veritr1x.bunker;

import android.animation.ValueAnimator;
import android.net.Uri;
import android.view.View;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import org.json.JSONException;
import org.json.JSONObject;
import java.io.File;
import java.util.function.Consumer;

/** The local setup, guest and player views share a renderer. The native host
 * controls which actions are available and handles every file picker. */
final class LauncherHome {
    static final String DESTINATION = "launcher-program";

    // Leave Close available when a remote host serves classic pages or a script fails.
    static final String HAS_CLOSE = "!!document.querySelector('a.v-action[href=\"/bunker/close\"]')";
    static String path(String action) {
        if (action != null) switch (action) {
            case "users": case "items": case "story": case "patcher": case "missions":
            case "decks": case "costumes": case "weapons": case "display": case "backups":
                return "/" + action;
        }
        return "/";
    }

    private final MainActivity host;
    private final FrameLayout frame;
    private View nativePage;
    private final Consumer<String> dispatch;
    private final Look look;
    private WebView web;
    private boolean loaded, requested, pending, eligible, lastReady;
    private int generation;
    private String status, sent;
    private JSONObject update, task;
    private long ended; // when the page's process last ended by itself
    // Told when the overview appears or goes, so the host can move its update panel.
    Runnable visibilityChanged = () -> {};
    private long revision;
    private static final String BASE = "https://bunker.invalid/";
    private static final int LOAD_LIMIT = 20_000; // a starting server and the page share a slow phone
    private final Runnable loadTimeout = this::fallback;

    LauncherHome(MainActivity activity, FrameLayout frame, View nativePage, Look look, Consumer<String> dispatch) {
        this.host = activity;
        this.frame = frame;
        this.nativePage = nativePage;
        nativePage.setVisibility(View.GONE);
        this.dispatch = dispatch;
        this.look = look;
    }

    void replaceClassicPage(View page) {
        page.setVisibility(nativePage.getVisibility());
        frame.removeView(nativePage);
        nativePage = page;
        frame.addView(page, 0, new FrameLayout.LayoutParams(-1, -1));
        frame.requestApplyInsets();
    }

    boolean visible() { return web != null && web.getVisibility() == View.VISIBLE; }

    // The OS Back button dismisses System before leaving the launcher.
    void back(Runnable leave) {
        if (!visible()) { leave.run(); return; }
        WebView current = web;
        web.evaluateJavascript("window.bunkerBack()", handled -> {
            if (current == web && !"true".equals(handled)) leave.run();
        });
    }

    // Discarding a snapshot on stop or reload must not reveal the classic page.
    void clear() {
        frame.removeCallbacks(loadTimeout);
        generation++;
        requested = pending = loaded = eligible = false;
        sent = status = null;
        WebView old = web;
        web = null;
        if (old != null) {
            boolean shown = old.getVisibility() == View.VISIBLE;
            frame.removeView(old);
            old.destroy();
            if (shown) visibilityChanged.run();
        }
    }

    /** The save or the game files changed: the next refresh draws the overview again. */
    void reload() {
        clear();
        revision = 0;
    }

    void showClassic() {
        if (eligible || requested) clear();
        nativePage.setVisibility(View.VISIBLE);
    }

    private void fallback() {
        showClassic();
        requested = true; // Wait for a new save or a fresh visit before retrying.
    }

    /** play: Deploy's words when it does something else, or "". remote: the computer whose server is used, or "". */
    void refresh(boolean show, String play, String remote, boolean ready, boolean busy, boolean inGame, boolean second, boolean choose,
                 boolean canPlay, boolean canEdit, boolean canArchive,
                 CharSequence files, CharSequence server, CharSequence save, CharSequence index, CharSequence notice) {
        if (!show) {
            showClassic();
            return;
        }
        File dir = FilesStore.data(host);
        File database = new File(dir,"game.db");
        eligible = true;
        try {
            status = new JSONObject().put("platform",Texts.t(host,"pods.platform.android")).put("dark",look.dark)
                .put("play",play).put("remote",remote).put("ready",ready).put("busy",busy).put("canClose",second).put("inGame",inGame)
                .put("canChoose",choose).put("canPlay",canPlay).put("canEdit",canEdit).put("canArchive",canArchive)
                .put("files",files.toString()).put("server",server.toString()).put("save",save.toString())
                .put("index",index.toString()).put("notice",notice.toString())
                .put("reducedMotion",!ValueAnimator.areAnimatorsEnabled()).put("update",banner()).toString();
        } catch (JSONException invalid) { showClassic(); return; }
        if (loaded && lastReady == ready) { sync(); return; }
        if (loaded) { String next = status; clear(); status = next; eligible = true; }
        lastReady = ready;
        // Retry a missing player only when the save changes or the launcher reopens.
        long stamp = Math.max(database.lastModified(), new File(dir,"game.db-wal").lastModified());
        // Opening SQLite can change the WAL timestamp itself. Never let a
        // status tick invalidate a successful snapshot that is still rendering.
        if (pending || requested && (web != null || revision == stamp)) return;
        requested = pending = true;
        revision = stamp;
        int request = ++generation;
        nativePage.setVisibility(View.GONE);
        // Bound the wait for both the local snapshot and the WebView's first status.
        frame.postDelayed(loadTimeout, LOAD_LIMIT);
        // On a computer's server the player is there: the page shows no player of this device.
        final String data = remote.isEmpty() ? dir.getAbsolutePath() : "";
        final String assets = FilesStore.root(host).getAbsolutePath();
        final String tools = remote.isEmpty() ? ToolsRuntime.directory(host).getAbsolutePath() : "";
        new Thread(() -> {
            try {
                String html = NativeBridge.launcherHome(data, assets, tools);
                host.runOnUiThread(() -> {
                    if (request != generation) return;
                    pending = false;
                    if (!eligible || host.isFinishing() || host.isDestroyed()) return;
                    if (html == null || html.isEmpty()) fallback();
                    else mount(html);
                });
            } catch (RuntimeException | LinkageError unavailable) {
                host.runOnUiThread(() -> { if (request == generation) fallback(); });
                android.util.Log.w("LunarTear","Launcher overview unavailable", unavailable);
            }
        }, "bunker-home").start();
    }

    /** The update offer or the running update for the overview's banner, or null for none. */
    void update(JSONObject next) {
        if (next == null ? update == null : update != null && next.toString().equals(update.toString())) return;
        update = next;
        if (status == null) return;
        try { status = new JSONObject(status).put("update", banner()).toString(); }
        catch (JSONException invalid) { return; }
        sync();
    }

    /** A running import, shown in the same banner before any update; null for none. Set before refresh. */
    void task(JSONObject next) { task = next; }
    private Object banner() { return task != null ? task : update != null ? update : JSONObject.NULL; }

    private void sync() {
        if (!loaded || web == null || status == null || status.equals(sent)) return;
        WebView current = web;
        sent = status;
        web.evaluateJavascript("window.bunkerStatus("+status+")", applied -> {
            if (web != current || !eligible) return;
            if (!"true".equals(applied)) { fallback(); return; }
            if (visible()) return;
            show(current);
        });
    }

    /** Shows the page once its pictures and font are in; the load limit covers one that never gets there. */
    private void show(WebView current) {
        if (web != current || !eligible || visible()) return;
        current.evaluateJavascript("window.bunkerDrawn===true", drawn -> {
            if (web != current || !eligible || visible()) return;
            if (!"true".equals(drawn)) { frame.postDelayed(() -> show(current), 50); return; }
            // JavaScript can finish before the first frame with the selected theme is drawn.
            current.postVisualStateCallback(generation, new WebView.VisualStateCallback() {
                @Override public void onComplete(long request) {
                    if (web != current || request != generation) return;
                    frame.removeCallbacks(loadTimeout);
                    current.setVisibility(View.VISIBLE);
                    visibilityChanged.run();
                }
            });
        });
    }

    private void mount(String html) {
        try {
            ToolsActivity.initWebView();
            web = new WebView(host);
            web.setVisibility(View.INVISIBLE);
            web.setBackgroundColor(look.paper);
            WebSettings settings = web.getSettings();
            settings.setAllowContentAccess(false);
            settings.setAllowFileAccess(false);
            settings.setBlockNetworkLoads(true);
            settings.setJavaScriptEnabled(true);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            web.setWebViewClient(new WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    // The document contains only local data. No external navigation,
                    // file access, HTTP listener or JavaScript bridge is needed.
                    Uri uri = request.getUrl();
                    if (view == web && visible() && eligible && request.isForMainFrame() &&
                            "bunker-home".equals(uri.getScheme()) && "tap".equals(uri.getAuthority()) &&
                            uri.getPathSegments().size() == 1) {
                        dispatch.accept(uri.getLastPathSegment());
                    }
                    return true;
                }
                @Override public void onPageFinished(WebView view, String url) {
                    if (view == web && BASE.equals(url)) { loaded = true; sync(); }
                }
                @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    if (view == web && request.isForMainFrame()) fallback();
                }
                @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                    if (view != web) return true;
                    // Android ends a page's process for memory. Load again; one that keeps ending gives way.
                    long now = android.os.SystemClock.elapsedRealtime();
                    boolean again = ended != 0 && now - ended < 10_000;
                    ended = now;
                    if (again) fallback(); else reload();
                    return true;
                }
            });
            frame.addView(web,new FrameLayout.LayoutParams(-1,-1));
            web.loadDataWithBaseURL(BASE,html,"text/html","UTF-8",null);
        } catch (RuntimeException | LinkageError unavailable) {
            fallback();
            android.util.Log.w("LunarTear","Keeping native launcher",unavailable);
        }
    }
}
