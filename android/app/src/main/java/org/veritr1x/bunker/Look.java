package org.veritr1x.bunker;

import android.app.Activity;
import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.*;
import android.graphics.drawable.*;
import android.util.AtomicFile;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.*;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.function.Supplier;

/**
 * The launcher's look, set in code: the Bunker terminal from NieR:Automata.
 * It uses no resources of its own, so it can be added to the game without
 * rebuilding the game's resource table. Light or dark follows the phone.
 */
final class Look {
    final boolean dark;
    final int paper,panel,ink,mid,line,grid,button,onButton,chip,ok,onOk,alert,quiet,onQuiet;
    final float density;
    final Context context;

    private Look(Context c) {
        context=c;
        density=c.getResources().getDisplayMetrics().density;
        String mode=display(c);
        dark="dark".equals(mode)||!"light".equals(mode)&&(c.getResources().getConfiguration().uiMode&Configuration.UI_MODE_NIGHT_MASK)==Configuration.UI_MODE_NIGHT_YES;
        if(dark){
            paper=0xff191813;panel=0xff201f19;ink=0xffd9d3ba;mid=0xffa8a28b;line=0x47d9d3ba;grid=0x09d9d3ba;
            button=0xffd9d3ba;onButton=0xff16150f;chip=0xff3b392f;ok=0xff9da27d;onOk=0xff16150f;alert=0xffe58a78;quiet=0xff2e2c25;onQuiet=0xff857f6c;
        }else{
            paper=0xffd3ceb8;panel=0xffd8d3bd;ink=0xff3a372f;mid=0xff4f4b40;line=0x593a372f;grid=0x0d3a372f;
            button=0xff1e1c18;onButton=0xffe4dfc8;chip=0xffbcb69e;ok=0xff6e7356;onOk=0xffece8d6;alert=0xff7a1c14;quiet=0xffbdb7a0;onQuiet=0xff6e6a5b;
        }
    }
    static Look of(Context c){return new Look(c);}

    /** Archive has its own process. SharedPreferences caches values per process,
     * so publish the choice atomically before a WebView can close or be killed. */
    private static AtomicFile displayFile(Context c){
        return new AtomicFile(new File(c.getFilesDir(),"lunar-display"));
    }
    static synchronized String display(Context c){
        try{
            return new String(displayFile(c).readFully(),StandardCharsets.UTF_8);
        }catch(IOException absent){
            // Preserve the existing choice on upgrade until the next change.
            return c.getSharedPreferences("lunar_look",Context.MODE_PRIVATE).getString("display","system");
        }
    }
    static synchronized void display(Context c,String mode){
        if(!"light".equals(mode)&&!"dark".equals(mode)&&!"system".equals(mode))return;
        AtomicFile file=displayFile(c);
        FileOutputStream stream=null;
        try{
            stream=file.startWrite();
            stream.write(mode.getBytes(StandardCharsets.UTF_8));
            file.finishWrite(stream);
        }catch(IOException error){
            if(stream!=null)file.failWrite(stream);
            android.util.Log.w("LunarTear","Could not save display choice",error);
        }
    }

    /** One narrow interface for both Pod Programs and Archive. */
    static void bindShell(WebView web,Supplier<String> hole,Runnable refresh){
        web.addJavascriptInterface(new Object(){
            @JavascriptInterface public String cutout(){return hole.get();}
            @JavascriptInterface public void setTheme(String mode){
                if(!"light".equals(mode)&&!"dark".equals(mode))return;
                display(web.getContext(),mode);
                web.post(refresh);
            }
        },"BunkerShell");
    }

    void refreshWeb(Activity activity,View body,WebView web,TextView message,String origin){
        apply(activity);
        body.setBackground(paper());
        message.setTextColor(ink);
        web.setBackgroundColor(paper);
        if(!origin.isEmpty()){
            String value=dark?"dark":"light";
            android.webkit.CookieManager.getInstance().setCookie(origin,"lunar_theme="+value+"; Path=/; SameSite=Strict");
            web.evaluateJavascript("window.BunkerAppearance&&BunkerAppearance.apply('"+value+"')",null);
        }
    }

    int dp(float n){return (int)(n*density+.5f);}

    /**
     * The camera hole on the left or right edge of a phone on its side, as the pages ask
     * for it (BunkerShell.cutout(): Pod Programs' and the Archive's base.html):
     * {side, top, bottom, depth} in CSS px, or "null".
     */
    static String cutout(android.view.WindowInsets insets,float density){
        android.view.DisplayCutout cut=insets.getDisplayCutout();
        if(cut==null)return "null";
        for(Rect r:cut.getBoundingRects()){
            if(r.isEmpty())continue;
            boolean left=r.left<=0&&cut.getSafeInsetLeft()>0,right=!left&&cut.getSafeInsetRight()>0&&r.left>0&&r.top>0;
            if(!left&&!right)continue;
            float top=r.top,bottom=r.bottom,depth=left?cut.getSafeInsetLeft():cut.getSafeInsetRight();
            // The band around a hole can be much wider than the hole: on Android 12+ its shape says where
            // the hole really is, so the tabs beside it step just past it.
            if(left&&android.os.Build.VERSION.SDK_INT>=31&&cut.getCutoutPath()!=null){
                android.graphics.RectF hole=new android.graphics.RectF();cut.getCutoutPath().computeBounds(hole,true);
                if(!hole.isEmpty()&&hole.left<r.right&&hole.right<=depth){top=hole.top;bottom=hole.bottom;depth=hole.right;}
            }
            return String.format(java.util.Locale.ROOT,"{\"side\":\"%s\",\"top\":%.1f,\"bottom\":%.1f,\"depth\":%.1f}",left?"left":"right",
                top/density,bottom/density,depth/density);
        }
        return "null";
    }
    static Typeface mono(){return Typeface.MONOSPACE;}

    /** System bars in the paper colour, with icons that stay readable on it. */
    void apply(Activity activity) {
        Window window=activity.getWindow();
        window.setStatusBarColor(paper);
        window.setNavigationBarColor(paper);
        window.getDecorView().setSystemUiVisibility(dark?0:View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }

    /** The paper: a flat colour under a faint square grid. */
    Drawable paper() {
        int step=Math.max(3,dp(3));
        Bitmap tile=Bitmap.createBitmap(step,step,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(tile);c.drawColor(paper);
        Paint p=new Paint();p.setColor(grid);
        c.drawRect(0,step-1,step,step,p);c.drawRect(step-1,0,step,step,p);
        BitmapDrawable d=new BitmapDrawable(context.getResources(),tile);
        d.setTileModeXY(Shader.TileMode.REPEAT,Shader.TileMode.REPEAT);
        return d;
    }

    /** A framed panel: a 2dp border, with corner brackets reaching out at top left and bottom right. */
    Drawable frame(){return frame(2);}
    /** A heavier frame for panels that float over the dimmed screen, such as the ⋮ menu. */
    Drawable floating(){return frame(3);}
    private Drawable frame(int strokeDp) {
        final int inset=dp(6),stroke=dp(strokeDp),bracket=dp(strokeDp+1),arm=dp(12+strokeDp);
        return new Drawable(){
            final Paint fill=new Paint(),edge=new Paint(),mark=new Paint();
            { fill.setColor(panel);edge.setColor(ink);edge.setStyle(Paint.Style.STROKE);edge.setStrokeWidth(stroke);mark.setColor(ink); }
            @Override public void draw(Canvas c){
                Rect b=getBounds();
                RectF r=new RectF(b.left+inset,b.top+inset,b.right-inset,b.bottom-inset);
                c.drawRect(r,fill);
                if(dark){Paint glow=new Paint(Paint.ANTI_ALIAS_FLAG);glow.setColor(0x10d9d3ba);glow.setStyle(Paint.Style.STROKE);glow.setStrokeWidth(dp(6));c.drawRect(r,glow);}
                c.drawRect(r.left+stroke/2f,r.top+stroke/2f,r.right-stroke/2f,r.bottom-stroke/2f,edge);
                float l=b.left,t=b.top,rr=b.right,bb=b.bottom;
                c.drawRect(l,t,l+arm,t+bracket,mark);c.drawRect(l,t,l+bracket,t+arm,mark);
                c.drawRect(rr-arm,bb-bracket,rr,bb,mark);c.drawRect(rr-bracket,bb-arm,rr,bb,mark);
            }
            @Override public void setAlpha(int a){}
            @Override public void setColorFilter(ColorFilter f){}
            @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
        };
    }
    /** Padding inside frame(), so content clears the border and its brackets. */
    int framePadding(){return dp(6+14);}

    TextView text(String value,float size,int color){
        TextView v=new TextView(context);v.setText(value);v.setTextSize(size);v.setTextColor(color);v.setLineSpacing(dp(2),1);return v;
    }
    TextView monoText(String value,float size,int color){
        TextView v=text(value,size,color);v.setTypeface(mono());v.setLetterSpacing(.06f);return v;
    }

    /** [ TITLE ────── ] */
    LinearLayout header(String title){return header(title,null);}

    /** A section header with its "i" beside the title (the iOS launcher's headers have theirs there too). */
    LinearLayout header(String title,TextView info){
        LinearLayout row=new LinearLayout(context);row.setGravity(Gravity.BOTTOM);
        TextView open=text("[",15,ink);open.setTypeface(null,Typeface.BOLD);row.addView(open);
        TextView name=text(Texts.upper(context,title),14,ink);name.setTypeface(null,Typeface.BOLD);name.setLetterSpacing(.3f);
        if(dark)name.setShadowLayer(dp(4),0,0,0x55d9d3ba);
        LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(-2,-2);np.setMargins(dp(10),0,dp(info==null?10:0),0);row.addView(name,np);
        if(info!=null){
            // Drawn in a box just bigger than its ring, so the header keeps its height (a 40dp box
            // would push it apart, and one pulled into the lines around it is clipped). The tap area
            // reaches out to 40dp wide and the whole header's height.
            int box=dp(INFO_DP+4);
            sizeInfo(info,box);
            LinearLayout.LayoutParams ip=new LinearLayout.LayoutParams(box,box);ip.setMargins(dp(6),0,dp(10),dp(1));row.addView(info,ip);
            row.post(()->{
                Rect hit=new Rect();info.getHitRect(hit);
                int wide=(dp(40)-box)/2;hit.left-=wide;hit.right+=wide;hit.top=0;hit.bottom=row.getHeight();
                row.setTouchDelegate(new android.view.TouchDelegate(hit,info));
            });
        }
        View rule=new View(context);rule.setBackgroundColor(ink);
        LinearLayout.LayoutParams rp=new LinearLayout.LayoutParams(0,dp(1),1);rp.setMargins(0,0,dp(8),dp(6));row.addView(rule,rp);
        TextView close=text("]",15,ink);close.setTypeface(null,Typeface.BOLD);row.addView(close);
        return row;
    }

    /** A status chip such as RUNNING or READY. */
    TextView chip(){
        TextView v=monoText("",11,ink);v.setPadding(dp(7),dp(2),dp(7),dp(2));v.setLetterSpacing(.1f);return v;
    }
    void chip(TextView v,String value,int background,int color){v.setText(value);v.setBackgroundColor(background);v.setTextColor(color);}

    private RippleDrawable pressable(Drawable base,int ripple){return new RippleDrawable(ColorStateList.valueOf(ripple),base,null);}
    /** The solid command button: DEPLOY, CREATE BACKUP. */
    Button solid(String label){
        Button b=new Button(context);b.setText(label);b.setAllCaps(false);b.setTextColor(onButton);b.setTextSize(15);b.setTypeface(null,Typeface.BOLD);b.setLetterSpacing(.32f);
        GradientDrawable base=new GradientDrawable();base.setColor(button);b.setBackground(pressable(base,dark?0x33000000:0x33ffffff));
        b.setStateListAnimator(null);return b;
    }
    /** The outlined button: ⋮, CHANGE, CLOSE. */
    Button outlined(String label){
        Button b=new Button(context);b.setText(label);b.setAllCaps(false);b.setTextColor(ink);b.setTextSize(12);b.setTypeface(null,Typeface.BOLD);b.setLetterSpacing(.2f);
        b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(0);b.setMinimumHeight(0);b.setPadding(dp(12),0,dp(12),0);
        GradientDrawable base=new GradientDrawable();base.setColor(0);base.setStroke(dp(2),ink);b.setBackground(pressable(base,line));
        b.setStateListAnimator(null);return b;
    }

    /**
     * A small round "i" beside what it explains: tapping it shows title and text in a
     * short dialog with Close. The ring is 20dp; the tap target is 40dp. Needs an Activity context.
     */
    static final int INFO_DP=18;
    /** An info icon drawn in a box of box pixels instead of the usual 40dp: the same ring and i. */
    private void sizeInfo(TextView v,int box){
        GradientDrawable ring=new GradientDrawable();ring.setShape(GradientDrawable.OVAL);ring.setColor(0);ring.setStroke(dp(1),ink);
        v.setBackground(pressable(new InsetDrawable(ring,(box-dp(INFO_DP))/2),line));
        v.setMinWidth(0);v.setMinHeight(0);v.setMinimumWidth(box);v.setMinimumHeight(box);
    }

    TextView info(String title,String text){
        // The same "i" as the pages (test_info_icon_size): an 18dp circle, a bold italic serif i, a 40dp tap area.
        TextView v=text("i",11,ink);v.setTypeface(Typeface.create(Typeface.SERIF,Typeface.BOLD_ITALIC));v.setLetterSpacing(0);v.setGravity(Gravity.CENTER);v.setIncludeFontPadding(false);
        GradientDrawable ring=new GradientDrawable();ring.setShape(GradientDrawable.OVAL);ring.setColor(0);ring.setStroke(dp(1),ink);
        v.setBackground(pressable(new InsetDrawable(ring,(dp(40)-dp(INFO_DP))/2),line));
        v.setMinWidth(dp(40));v.setMinHeight(dp(40));v.setLayoutParams(new LinearLayout.LayoutParams(dp(40),dp(40)));
        v.setContentDescription(Texts.t(context,"common.more_information"));v.setFocusable(true);v.setClickable(true);
        v.setOnClickListener(x->new android.app.AlertDialog.Builder(context,dark?android.R.style.Theme_DeviceDefault_Dialog_Alert:android.R.style.Theme_DeviceDefault_Light_Dialog_Alert)
            .setTitle(title).setMessage(text).setPositiveButton(Texts.t(context,"common.close"),null).show());
        return v;
    }

    /** The import bar: 20 blocks filling left to right. */
    static final class Segments extends View {
        private final Look look;
        private int permille;
        Segments(Look look){super(look.context);this.look=look;}
        void setPermille(int value){permille=Math.max(0,Math.min(1000,value));setContentDescription(Texts.t(look.context,"launcher.progress.percent","n",Texts.number(look.context,permille/10)));invalidate();}
        @Override protected void onDraw(Canvas c){
            int n=20,gap=look.dp(3),filled=Math.round(permille/1000f*n);float w=(getWidth()-gap*(n-1))/(float)n;Paint p=new Paint();
            for(int i=0;i<n;i++){p.setColor(i<filled?look.ink:(look.dark?0x2ed9d3ba:0x2e3a372f));float x=i*(w+gap);c.drawRect(x,0,x+w,getHeight(),p);}
        }
    }

    /** The footer: a double rule and the sign-off (NieR flavour: kept in English in every language). */
    LinearLayout footer(){
        LinearLayout f=new LinearLayout(context);f.setOrientation(LinearLayout.VERTICAL);
        View a=new View(context);a.setBackgroundColor(ink);f.addView(a,new LinearLayout.LayoutParams(-1,dp(1)));
        View b=new View(context);b.setBackgroundColor(ink);LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(-1,dp(1));bp.setMargins(0,dp(2),0,0);f.addView(b,bp);
        TextView sign=text("END OF TRANSMISSION // GLORY TO MANKIND",10,mid);sign.setLetterSpacing(.24f);sign.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(-1,-2);sp.setMargins(0,dp(14),0,dp(18));f.addView(sign,sp);
        return f;
    }

    /** The Bunker emblem (android/tools/bunker_icon.py), as a monochrome notification icon. */
    static Icon emblem(Context c){
        Bitmap bitmap=asset(c,"lunar/bunker-emblem-notification.png");
        return bitmap!=null?Icon.createWithBitmap(bitmap):Icon.createWithResource(c,c.getApplicationInfo().icon);
    }
    /** The Bunker emblem on the launcher's paper, as an adaptive launcher shortcut icon. */
    static Icon shortcutEmblem(Context c){
        Bitmap bitmap=asset(c,"lunar/bunker-emblem-shortcut.png");
        return bitmap!=null?Icon.createWithAdaptiveBitmap(bitmap):Icon.createWithResource(c,c.getApplicationInfo().icon);
    }
    private static Bitmap asset(Context c,String path){
        try(java.io.InputStream in=c.getAssets().open(path)){return BitmapFactory.decodeStream(in);}catch(java.io.IOException e){return null;}
    }
}
