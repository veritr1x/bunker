package org.veritr1x.bunker;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;

// Geometry in the game's 540-high menu coordinates.
final class FilterFrame extends Drawable {
    static final int PAPER=0xffe6e1ca, SAND=0xffcac29f, INK=0xff292321, BLACK=0xff090707;
    enum Shape { BUTTON, TAB, PANEL, TITLE, SEARCH, CLOSE, CHECK, RADIO, HEADER, PICKER }
    static final int LEFT=1, RIGHT=2, WARNING=4;
    private final float scale;
    private final Shape shape;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Path path = new Path();
    private final RectF rect = new RectF();
    private boolean active, pressed;
    private int edges, weapon, stars;
    private Bitmap face;

    FilterFrame(float scale, Shape shape) {
        this.scale = scale;
        this.shape = shape;
    }

    void edges(int value) { edges = value; invalidateSelf(); }
    void weapon(int value) { weapon = value; }
    void stars(int value) { stars = value; }
    void face(Bitmap value) { face = value; invalidateSelf(); }

    @Override public boolean isStateful() { return true; }
    @Override protected boolean onStateChange(int[] states) {
        boolean selected = false, down = false;
        for (int state : states) {
            selected |= state == android.R.attr.state_selected;
            down |= state == android.R.attr.state_pressed;
        }
        if (selected == active && down == pressed) return false;
        active = selected;
        pressed = down;
        invalidateSelf();
        return true;
    }

    private void color(int argb, float width) {
        paint.setColor(argb);
        paint.setStyle(width == 0 ? Paint.Style.FILL : Paint.Style.STROKE);
        paint.setStrokeWidth(width);
    }

    private void frame(Canvas c, float w, float h, float inset, float left, float right, int argb, float line) {
        color(argb,line);
        path.reset();
        path.moveTo(inset,h/2);
        path.lineTo(inset+left,inset);
        path.lineTo(w-inset-right,inset);
        path.lineTo(w-inset,h/2);
        path.lineTo(w-inset-right,h-inset);
        path.lineTo(inset+left,h-inset);
        path.close();
        c.drawPath(path,paint);
    }

    private void diamond(Canvas c, float x, float y, float radius, int argb, float width) {
        c.save();
        c.translate(x,y);
        c.rotate(45);
        color(argb,width);
        c.drawRect(-radius,-radius,radius,radius,paint);
        c.restore();
    }

    private void tab(Canvas c,float w,float h) {
        int fill = active ? 0xffc4bc9a : 0xff2c2624;
        int rim = active ? 0xff2c2624 : 0xff736c58;
        boolean left = (edges & LEFT) != 0, right = (edges & RIGHT) != 0;
        frame(c,w,h,.5f,left?4:0,right?4:0,fill,0);
        frame(c,w,h,2,left?4:0,right?4:0,rim,1.3f);
        for (int i=0;i<2;i++) {
            if (i==0 ? left : right) {
                color(rim,1);
                c.drawLine(7,2,3,h/2,paint);
                c.drawLine(3,h/2,7,h-2,paint);
                c.drawLine(9,2,5,h/2,paint);
                c.drawLine(5,h/2,9,h-2,paint);
            }
            c.scale(-1,1,w/2,h/2);
        }
        if ((edges & WARNING)!=0) diamond(c,w-15,h/2,2.9f,active?INK:SAND,0);
    }

    private void action(Canvas c,float w,float h) {
        int rim = active ? INK : SAND;
        frame(c,w,h,.6f,17,17,active ? SAND : 0xff3f3833,0);
        frame(c,w,h,.9f,17,17,SAND,1.5f);
        frame(c,w,h,3.6f,14,14,rim,1.6f);
        for (int i=0;i<2;i++) {
            color(rim,1.5f);
            c.drawLine(30,3,16,h/2,paint);
            c.drawLine(16,h/2,30,h-3,paint);
            for (int k=1;k<5;k++) {
                float top = 3+k*3, x = 18-k*3;
                c.drawLine(x,top,x+12,top,paint);
                c.drawLine(x,h-top,x+12,h-top,paint);
            }
            c.scale(-1,1,w/2,h/2);
        }
    }

    private void mark(Canvas c,float h,boolean radio,boolean header) {
        c.save();
        c.translate(header?12:14,h/2);
        if (radio) c.rotate(45);
        float s = radio ? 9.5f : header ? 11.5f : 12;
        color(BLACK,0);
        c.drawRect(-s,-s,s,s,paint);
        color(header?BLACK:0xff655e49,1.1f);
        c.drawRect(-s,-s,s,s,paint);
        color(radio?0xff463f34:0xff8c8367,1);
        c.drawRect(-s+4,-s+4,s-4,s-4,paint);
        if (active) {
            if (radio) {
                color(SAND,0);
                c.drawRect(-4,-4,4,4,paint);
            } else {
                color(SAND,3);
                path.reset();
                path.moveTo(-4.7f,-.6f);
                path.lineTo(-1.5f,2.8f);
                path.lineTo(4.7f,-3.6f);
                c.drawPath(path,paint);
            }
        }
        c.restore();
    }

    private void insignia(Canvas c, float h) {
        c.save();
        c.translate(44,h/2);
        if (face != null) {
            diamond(c,0,0,9.5f,0xff171210,0);
            diamond(c,0,0,8.6f,0xff766c50,1);
            c.save();
            path.reset();
            path.moveTo(0,-13);
            path.lineTo(13,0);
            path.lineTo(0,13);
            path.lineTo(-13,0);
            path.close();
            c.clipPath(path);
            paint.setColor(0xffffffff);
            float s=10.5f/Math.max(face.getWidth(),face.getHeight());
            float x=s*face.getWidth(), y=s*face.getHeight();
            rect.set(-x,-y,x,y);
            c.drawBitmap(face,null,rect,paint);
            c.restore();
        } else if (weapon>0) {
            diamond(c,0,0,8.5f,0xff292422,0);
            color(SAND,0);
            switch (weapon) {
                case 1:
                case 3:
                    float r=weapon==1?1.45f:3.7f;
                    path.reset();
                    path.moveTo(-r,3); path.lineTo(-r,-4); path.lineTo(0,-8);
                    path.lineTo(r,-4); path.lineTo(r,3); path.close();
                    c.drawPath(path,paint);
                    c.drawRect(-4.5f,3,4.5f,4.5f,paint);
                    c.drawRect(-1,4,1,8,paint);
                    break;
                case 2:
                    diamond(c,0,-4,2.6f,SAND,0);
                    c.drawRect(-.9f,-3,.9f,8,paint);
                    break;
                case 4:
                    c.drawRect(-4,-4,4,2,paint);
                    c.drawRect(-5,0,-3,3,paint);
                    c.drawRect(-3,3,4,5,paint);
                    break;
                case 5:
                    color(SAND,2);
                    rect.set(-5,-9,5,-1);
                    c.drawArc(rect,20,140,false,paint);
                    diamond(c,0,-6,1.65f,SAND,0);
                    c.drawRect(-1,-2,1,8,paint);
                    break;
                case 6:
                    c.drawRect(-7,-3,6,1,paint);
                    c.drawRect(3,-4,6,0,paint);
                    c.skew(.3f,0);
                    c.drawRect(1,0,5,6,paint);
                    break;
            }
        } else if (stars>0) {
            int tint=stars==2?0xffbcbcb9:stars==3?0xffd6c478:0xff83b3c1;
            for (int n=0;n<stars;n++) {
                color(tint,1.6f);
                c.drawLine(-5,-2,4,5,paint);
                c.drawLine(5,-2,-4,5,paint);
                diamond(c,0,-2,2.1f,tint,0);
                c.drawRect(-.65f,-6,.65f,-2,paint);
                c.translate(15,0);
            }
        }
        c.restore();
    }

    @Override public void draw(Canvas c) {
        c.save();
        c.translate(getBounds().left,getBounds().top);
        c.scale(scale,scale);
        float w=getBounds().width()/scale, h=getBounds().height()/scale;
        switch (shape) {
            case BUTTON:
                frame(c,w,h,1,6,6,0x8c221d1c,0);
                frame(c,w,h,1,6,6,active?0xddcac29f:0x8de6e1cc,1.7f);
                frame(c,w,h,5,4,4,active?0xddcac29f:0x8de6e1cc,1.7f);
                if (active) {
                    diamond(c,w-8,6,4.4f,0xffba8379,0);
                    diamond(c,w-8,6,4.4f,INK,1.2f);
                }
                break;
            case CLOSE: action(c,w,h); break;
            case TAB: tab(c,w,h); break;
            case CHECK:
            case RADIO:
            case HEADER:
                mark(c,h,shape==Shape.RADIO,shape==Shape.HEADER);
                insignia(c,h);
                break;
            case PICKER:
                color(0xff302b26,0);
                c.drawRect(0,0,w,h,paint);
                color(0xff766f59,1);
                c.drawRect(.5f,.5f,w-.5f,h-.5f,paint);
                color(SAND,2);
                path.reset();
                path.moveTo(w-19,h/2-6);
                path.lineTo(w-13,h/2);
                path.lineTo(w-19,h/2+6);
                c.drawPath(path,paint);
                break;
            case PANEL:
                h-=30;
                color(0xf9060505,0);
                c.drawRect(5,4,w-5,h-4,paint);
                color(0xff554d40,1);
                c.drawRect(5,4,w-5,h-4,paint);
                for (int i=0;i<4;i++) {
                    c.save();
                    c.scale(i%2==0?1:-1,i<2?1:-1,w/2,h/2);
                    color(0xff2c2624,0);
                    c.drawRect(4,3,13,12,paint);
                    color(SAND,1.6f);
                    c.drawRect(3,2,7,6,paint);
                    c.restore();
                }
                break;
            case TITLE:
                color(SAND,1);
                for (int i=0;i<2;i++) {
                    float end=w*.18f;
                    c.drawLine(0,h/2,end,h/2,paint);
                    for (int k=0;k<3;k++)
                        diamond(c,end+4*k,h/2,4.6f+k,SAND,1.4f);
                    c.scale(-1,1,w/2,h/2);
                }
                break;
            case SEARCH:
                color(0xcc161311,0);
                c.drawRect(0,0,w,h,paint);
                color(0xff635b4a,1);
                c.drawRect(.5f,.5f,w-.5f,h-.5f,paint);
                color(SAND,1.6f);
                c.drawCircle(14,h/2-1.5f,5,paint);
                c.drawLine(18,h/2+2,23,h/2+7,paint);
                break;
        }
        if (pressed && shape != Shape.BUTTON) {
            color(0x14fff6d8,0);
            c.drawRect(0,0,w,h,paint);
        }
        c.restore();
    }

    @Override public void setAlpha(int a) { paint.setAlpha(a); }
    @Override public void setColorFilter(ColorFilter f) { paint.setColorFilter(f); }
    @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
}
