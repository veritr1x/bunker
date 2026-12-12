package org.veritr1x.bunker;

import android.annotation.TargetApi;
import android.app.Activity;
import android.graphics.PixelFormat;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Display;
import android.view.Surface;
import android.view.SurfaceControl;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.widget.VideoView;

/**
 * The game's SurfaceView remains responsible for input, timing and the SDR
 * image. Only show its HDR child once EGL has presented a real HDR10 buffer.
 * All ownership changes run on the UI thread, including rotation and resume.
 */
@TargetApi(29)
final class SceneOutput implements SurfaceHolder.Callback {
    private static final Handler UI = new Handler(Looper.getMainLooper());
    private static SceneOutput active;
    private static int serial;
    private final View root;
    private final SurfaceView game;
    private SurfaceControl child;
    private Surface output;
    private int generation, width, height;

    private SceneOutput(View root, SurfaceView view) {
        this.root = root;
        game = view;
    }

    static void watch(Activity activity) {
        View root = activity.getWindow().getDecorView();
        // Unity may add its SurfaceView after onStart, or replace it later.
        root.getViewTreeObserver().addOnGlobalLayoutListener(() -> {
            SurfaceView view = findGame(root);
            if (view == null || (active != null && active.game == view)) return;
            if (active != null) active.detach();
            active = new SceneOutput(root, view);
            SurfaceHolder holder = view.getHolder();
            holder.addCallback(active);
            if (holder.getSurface().isValid()) active.create(holder);
        });
        root.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override public void onViewAttachedToWindow(View view) {}
            @Override public void onViewDetachedFromWindow(View view) {
                if (active != null && active.root == view) active.detach();
            }
        });
    }

    private static SurfaceView findGame(View view) {
        if (view.getVisibility() != View.VISIBLE || view instanceof VideoView) return null;
        if (view instanceof SurfaceView) return (SurfaceView)view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup)view;
            for (int i = 0; i < group.getChildCount(); ++i) {
                SurfaceView child = findGame(group.getChildAt(i));
                if (child != null) return child;
            }
        }
        return null;
    }

    private void detach() {
        game.getHolder().removeCallback(this);
        destroy();
        active = null;
    }

    @Override public void surfaceCreated(SurfaceHolder holder) { create(holder); }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) { create(holder); }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { destroy(); }

    @SuppressWarnings("deprecation") // Display.Mode lists the active mode on Android 14 and newer.
    private void create(SurfaceHolder holder) {
        if (this != active) return;
        int w = holder.getSurfaceFrame().width(), h = holder.getSurfaceFrame().height();
        if (output != null && output.isValid() && width == w && height == h) return;
        destroy();
        Display display = game.getDisplay();
        if (display == null || w <= 0 || h <= 0) return;
        try {
            Display.HdrCapabilities caps = display.getHdrCapabilities();
            boolean hdr10 = false;
            int[] types = Build.VERSION.SDK_INT >= 34 ? display.getMode().getSupportedHdrTypes()
                                                     : caps.getSupportedHdrTypes();
            for (int type : types) {
                if (type == Display.HdrCapabilities.HDR_TYPE_HDR10) hdr10 = true;
            }
            if (!hdr10) {
                Log.i("Bunker", "HDR10 unavailable on this screen, using SDR");
                return;
            }
            SurfaceControl parent = game.getSurfaceControl();
            if (parent == null || !parent.isValid()) return;
            child = new SurfaceControl.Builder().setName("Bunker.HDR10").setParent(parent)
                    .setBufferSize(w, h).setFormat(PixelFormat.RGBA_1010102).setOpaque(true).build();
            try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
                tx.setLayer(child, 1).setVisibility(child, false).apply();
            }
            output = new Surface(child);
            width = w;
            height = h;
            bind(output, generation = ++serial, caps.getDesiredMaxLuminance());
        } catch (RuntimeException | LinkageError error) {
            Log.w("Bunker", "HDR surface unavailable, using SDR", error);
            destroy();
        }
    }

    private void destroy() {
        if (output != null) {
            try { bind(null, ++serial, 0); } catch (LinkageError ignored) {}
            output.release();
            output = null;
        }
        if (child != null) {
            try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
                tx.setVisibility(child, false).reparent(child, null).apply();
            } catch (RuntimeException ignored) {} // parent already gone
            child.release();
            child = null;
        }
    }

    // From the render thread. A callback for a retired surface must never
    // reveal an uninitialized replacement.
    private static void presented(int generation, boolean shown) {
        UI.post(() -> {
            SceneOutput current = active;
            if (current == null || current.generation != generation || current.child == null) return;
            try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
                tx.setVisibility(current.child, shown).apply();
            } catch (RuntimeException ignored) {
                current.destroy();
            }
        });
    }

    private static native void bind(Surface output, int generation, float maximum);
}
