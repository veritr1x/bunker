package org.veritr1x.bunker;

import android.animation.ValueAnimator;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;
import android.view.MotionEvent;
import android.view.View;
import android.widget.FrameLayout;
import android.view.animation.LinearInterpolator;

// A real, temporary child of the content frame keeps the SurfaceView from
// clipping the burst to the transparent region surrounding the tapped view.
final class FilterTouch extends Drawable {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private float time;

    static void attach(View button, float scale, boolean shrink) {
        button.setSoundEffectsEnabled(false);
        button.setOnTouchListener((v,e) -> {
            if (!v.isEnabled() || !ValueAnimator.areAnimatorsEnabled()) return false;
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    if (shrink) v.animate().scaleX(.9f).scaleY(.9f).setDuration(85).start();
                    break;
                case MotionEvent.ACTION_CANCEL:
                case MotionEvent.ACTION_UP:
                    if (shrink) v.animate().scaleX(1).scaleY(1).setDuration(95).start();
                    if (e.getActionMasked() == MotionEvent.ACTION_UP && e.getX() >= 0 &&
                            e.getX() < v.getWidth() && e.getY() >= 0 && e.getY() < v.getHeight())
                        new FilterTouch(v.getRootView(),e.getRawX(),e.getRawY(),scale);
                    break;
            }
            return false;
        });
    }

    private FilterTouch(View root, float x, float y, float scale) {
        View parent = root.findViewById(android.R.id.content);
        if (!(parent instanceof FrameLayout)) return;
        FrameLayout layer = (FrameLayout)parent;
        int[] pos = new int[2];
        layer.getLocationOnScreen(pos);
        int cx = Math.round(x)-pos[0], cy = Math.round(y)-pos[1], r = Math.round(54*scale);
        View effect = new View(root.getContext());
        effect.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        effect.setBackground(this);
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(2*r,2*r);
        lp.leftMargin=cx-r;
        lp.topMargin=cy-r;
        layer.addView(effect,lp);
        ValueAnimator animation = ValueAnimator.ofFloat(0,1);
        animation.setDuration(610);
        animation.setInterpolator(new LinearInterpolator());
        animation.addUpdateListener(a -> {
            time = a.getAnimatedFraction();
            if (time >= 1) layer.removeView(effect);
            else invalidateSelf();
        });
        animation.start();
    }

    private void diamond(Canvas c, float x, float radius, float alpha, boolean filled) {
        if (alpha <= 0 || radius <= 0) return;
        c.save();
        c.translate(x,0);
        c.rotate(45);
        paint.setColor(0xfffffff7);
        paint.setAlpha(Math.round(255*Math.min(1,alpha)));
        paint.setStyle(filled ? Paint.Style.FILL : Paint.Style.STROKE);
        paint.setStrokeWidth(1.5f);
        c.drawRect(-radius,-radius,radius,radius,paint);
        c.restore();
    }

    @Override public void draw(Canvas c) {
        c.save();
        c.translate(getBounds().exactCenterX(),getBounds().exactCenterY());
        float scale = getBounds().width()/108f;
        c.scale(scale,scale);
        float p = Math.min(1,time*3.5f);
        float spread = Math.max(0,1-time*1.95f);
        float distance = 35*(1-spread*spread);
        for (int i=0;i<4;i++) {
            diamond(c,7*p,2+1.2f*p,1.28f-1.9f*time,false);
            diamond(c,distance,4,Math.min(6*time,1.65f-2.5f*time),false);
            diamond(c,35+time*14,1.8f,Math.min((time-.25f)*7,(1-time)*2),true);
            c.rotate(90);
        }
        c.restore();
    }

    @Override public void setAlpha(int a) { paint.setAlpha(a); }
    @Override public void setColorFilter(ColorFilter f) { paint.setColorFilter(f); }
    @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
}
