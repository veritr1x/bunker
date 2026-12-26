package org.veritr1x.bunker;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.os.*;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONObject;
import java.io.File;

/** The Archive: story, records, characters, pictures, movies and music from the imported game files. Read only, so the game keeps running.
 *  It runs in a process of its own, ended when the Archive closes. */
public final class ArchiveActivity extends ControllerActivity {
    private static boolean webInitialized;
    /** A WebView folder can be used by one process at a time; Pod Programs keeps "lunar_tools" in the server's. */
    private static synchronized void initWebView(){if(!webInitialized){WebView.setDataDirectorySuffix("lunar_archive");webInitialized=true;}}
    private WebView web;
    private TextView message;
    private FrameLayout stage;
    private LinearLayout body,bar;
    /** A phone on its side (as Pod Programs, ToolsActivity): no top bar or system bars, and the page runs under the camera hole. */
    private boolean compact, pageFailed, pageHasClose;
    /** The 3D viewer asked for the whole screen (full.js): laid out as on a phone on its side, whichever way it is held. */
    private boolean pageFull;
    /** As in ToolsActivity: no bar while the new design's page loads. */
    private boolean waiting;
    /** Where the camera hole is, for the page (BunkerShell.cutout(), base.html): JSON, or null. */
    private volatile String cutout="null";
    private View fullscreen;
    private WebChromeClient.CustomViewCallback exitFullscreen;
    private int portraitBefore;
    private String origin="";
    private Look look;
    private int dp(int n){return look.dp(n);}
    private static final int SAVE=1;
    /** The page to open instead of the home page (from Pod Programs' timeline, ArchiveLinks). */
    static final String PATH="path";
    private byte[] pending;

    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        look=Look.of(this);look.apply(this);
        waiting=MainActivity.newDesign(this);
        if(Build.VERSION.SDK_INT>=33)getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,this::back);
        initWebView();
        stage=new FrameLayout(this);
        body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setBackground(look.paper());
        stage.addView(body,new FrameLayout.LayoutParams(-1,-1));
        stage.setOnApplyWindowInsetsListener((view,insets)->{
            if(compact){body.setPadding(0,0,0,0);hole(Look.cutout(insets,getResources().getDisplayMetrics().density));}
            else{body.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());hole("null");}
            return insets;
        });
        // The Bunker's top bar: where you are, and the way back. On a phone on its side
        // it goes, as in Pod Programs: the page's tab column carries the title and Close (/bunker/close).
        bar=new LinearLayout(this);bar.setPadding(dp(18),dp(12),dp(18),dp(4));bar.setGravity(Gravity.CENTER_VERTICAL);body.addView(bar);
        LinearLayout titles=new LinearLayout(this);titles.setOrientation(LinearLayout.VERTICAL);
        TextView caption=look.monoText("BUNKER // ARCHIVE",10,look.mid);caption.setLetterSpacing(.2f);titles.addView(caption);
        TextView title=look.text(Texts.upper(this,Texts.t(this,"archive.menu.archive")),22,look.ink);title.setTypeface(null,android.graphics.Typeface.BOLD);title.setLetterSpacing(.28f);titles.addView(title);
        bar.addView(titles,new LinearLayout.LayoutParams(0,-2,1));
        Button close=look.outlined(Texts.upper(this,Texts.t(this,"common.close")));close.setPadding(dp(16),0,dp(16),0);close.setOnClickListener(v->finish());bar.addView(close,new LinearLayout.LayoutParams(-2,dp(44)));
        message=look.monoText("> "+Texts.t(this,"launcher.archive.opening"),13,look.ink);message.setGravity(Gravity.CENTER);message.setPadding(dp(24),dp(24),dp(24),dp(24));body.addView(message,new LinearLayout.LayoutParams(-1,0,1));
        web=new WebView(this);web.setBackgroundColor(look.paper);web.setVisibility(View.GONE);body.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        Look.bindShell(web,()->cutout,this::syncTheme);
        WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);settings.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){
                if(request.isForMainFrame()&&local(request.getUrl().toString())&&"/bunker/programs".equals(request.getUrl().getPath())){
                    // A deep link already has a live ToolsActivity beneath it.
                    if(!getIntent().hasExtra(PATH))startActivity(new Intent(ArchiveActivity.this,ToolsActivity.class)
                        .putExtra(SecondScreenActivity.FROM,getIntent().getBooleanExtra(SecondScreenActivity.FROM,false)));
                    finish();
                    return true;
                }
                // The page's Close calls the native action in either orientation.
                if(local(request.getUrl().toString())&&"/bunker/close".equals(request.getUrl().getPath())){finish();return true;}
                return !local(request.getUrl().toString());
            }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){pageFailed=false;pageFull(false);}
            @Override public void onPageFinished(WebView view,String url){
                if(!local(url)||pageFailed)return;
                message.setVisibility(View.GONE);
                // The first page comes in briefly instead of at a stroke. Later ones have their own way in
                // (visual.css). With animations off in the system's settings this takes no time.
                if(web.getVisibility()!=View.VISIBLE){web.setAlpha(0f);web.animate().alpha(1f).setDuration(140).start();}
                web.setVisibility(View.VISIBLE);
                view.evaluateJavascript(LauncherHome.HAS_CLOSE, value->{
                    if(!isDestroyed()&&!pageFailed&&url.equals(view.getUrl())){
                        pageHasClose="true".equals(value);
                        waiting=false;
                        updateBar();
                    }
                });
            }
            @Override public void onReceivedError(WebView view,WebResourceRequest request,WebResourceError error){if(request.isForMainFrame())show("> "+Texts.t(ArchiveActivity.this,"launcher.archive.could_not_open"));}
        });
        // Pictures from the page ("Save PNG", the 3D snapshot) go where the user picks; WebView ignores download links.
        web.addJavascriptInterface(new Object(){
            @JavascriptInterface public void savePng(String name,String dataUrl){
                byte[] png;
                try{png=android.util.Base64.decode(dataUrl.substring(dataUrl.indexOf(',')+1),android.util.Base64.DEFAULT);}catch(IllegalArgumentException e){return;}
                if(png.length<8||png[0]!=(byte)0x89||png[1]!='P'||png[2]!='N'||png[3]!='G')return;
                String file=name.replaceAll("[^A-Za-z0-9._-]","_");if(!file.endsWith(".png"))file+=".png";
                final String title=file;
                runOnUiThread(()->{
                    if(isFinishing())return;
                    pending=png;
                    startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/png").putExtra(Intent.EXTRA_TITLE,title),SAVE);
                });
            }
            @JavascriptInterface public void fullScreen(boolean on){runOnUiThread(()->pageFull(on));}
        },"bunkerFiles");
        // Movies can go full screen.
        web.setWebChromeClient(new WebChromeClient(){
            @Override public void onShowCustomView(View view,CustomViewCallback callback){
                if(fullscreen!=null){callback.onCustomViewHidden();return;}
                fullscreen=view;exitFullscreen=callback;view.setBackgroundColor(0xff000000);stage.addView(view,new FrameLayout.LayoutParams(-1,-1));
                // Movies are wide: turn to landscape and hide the system bars until full screen ends.
                portraitBefore=getResources().getConfiguration().orientation==android.content.res.Configuration.ORIENTATION_PORTRAIT?1:0;
                setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
                systemBars(false);
            }
            @Override public void onHideCustomView(){leaveFullscreen();}
        });
        setContentView(stage);
        applyCompact(getResources().getConfiguration());
        // A computer's Archive (RemoteServer): opened through the forwarder, without starting one here.
        if(RemoteServer.active(this)){
            final String remote=RemoteServer.archive(this);
            final boolean files=FilesStore.ready(this);
            new Thread(()->{
                // A Lunar Tear server has none: this device's own, when its game files are here; else the forwarder's page says so.
                final boolean own=files&&lunarTear(remote);
                runOnUiThread(()->{
                    if(isFinishing())return;
                    if(own){startOwn();return;}
                    origin=remote;
                    CookieManager.getInstance().setCookie(origin,"lunar_design="+(MainActivity.newDesign(this)?"new":"classic")+"; Path=/; SameSite=Strict");
                    CookieManager.getInstance().setCookie(origin,"lunar_theme="+(look.dark?"dark":"light")+"; Path=/; SameSite=Strict",ok->web.loadUrl(origin+start()));
                });
            },"archive-server").start();
            return;
        }
        startOwn();
    }
    /** Whether the forwarder plays on a Lunar Tear server as its own project runs it (mobile/lunar_tear.go): its Archive port then says so. */
    private static boolean lunarTear(String archive){
        java.net.HttpURLConnection connection=null;
        try{
            connection=(java.net.HttpURLConnection)new java.net.URL(archive+"/bunker/server").openConnection();
            connection.setConnectTimeout(1500);connection.setReadTimeout(3000);
            if(connection.getResponseCode()!=200||!String.valueOf(connection.getContentType()).startsWith("application/json"))return false;
            try(java.io.InputStream in=connection.getInputStream()){
                byte[] body=new byte[512];int n=in.read(body);
                return n>0&&"lunar-tear".equals(new JSONObject(new String(body,0,n,"UTF-8")).optString("server"));
            }
        }catch(Exception e){return false;}
        finally{if(connection!=null)connection.disconnect();}
    }
    /** This device's own Archive, from its game files. */
    private void startOwn(){
        final File assets=FilesStore.root(this),data=new File(getFilesDir(),"archive");
        new Thread(()->{
            try{
                if(!Python.isStarted())Python.start(new AndroidPlatform(getApplicationContext()));
                JSONObject server=new JSONObject(Python.getInstance().getModule("android_archive").callAttr("start",assets.getAbsolutePath(),data.getAbsolutePath()).toString());
                final String url=server.getString("url"),token=server.getString("token");
                runOnUiThread(()->{
                    if(isFinishing())return;
                    origin=url;
                    // WebView takes light or dark from the app's theme, not the launcher's choice; tell the page.
                    CookieManager.getInstance().setCookie(origin,"lunar_design="+(MainActivity.newDesign(this)?"new":"classic")+"; Path=/; SameSite=Strict");
                    CookieManager.getInstance().setCookie(origin,"lunar_theme="+(look.dark?"dark":"light")+"; Path=/; SameSite=Strict");
                    CookieManager.getInstance().setCookie(origin,"lunar_archive="+token+"; Path=/; HttpOnly; SameSite=Strict",ok->web.loadUrl(origin+start()));
                });
            }catch(Exception|LinkageError error){
                android.util.Log.e("LunarTear","Archive startup failed",error);
                runOnUiThread(()->show("> "+Texts.t(ArchiveActivity.this,"launcher.archive.could_not_start","error",Texts.said(ArchiveActivity.this,ServerService.message(error)))));
            }
        },"archive-start").start();
    }
    private String start(){String path=ArchiveLinks.path("bunker-archive:"+getIntent().getStringExtra(PATH));return path==null?"/":path;}
    // The Archive handles turning itself (configChanges), so it follows the phone here, not in onCreate.
    @Override public void onConfigurationChanged(android.content.res.Configuration config){super.onConfigurationChanged(config);applyCompact(config);}
    /** A phone on its side (the pages' own test: automata.css): the page has the whole screen, under the camera hole. */
    private void applyCompact(android.content.res.Configuration config){
        compact=pageFull||config.orientation==android.content.res.Configuration.ORIENTATION_LANDSCAPE&&config.screenHeightDp<600&&config.screenWidthDp>=560;
        WindowManager.LayoutParams attrs=getWindow().getAttributes();
        attrs.layoutInDisplayCutoutMode=compact?WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES:WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_DEFAULT;
        getWindow().setAttributes(attrs);
        updateBar();
        if(fullscreen==null)systemBars(!compact);
        stage.requestApplyInsets();
    }
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused&&compact&&fullscreen==null)systemBars(false);}
    private void pageFull(boolean on){
        if(pageFull==on||isFinishing())return;
        pageFull=on;applyCompact(getResources().getConfiguration());
    }
    /** Tells the page where the camera hole is now; a phone turned from one side to the other keeps the page. */
    private void hole(String json){
        if(json.equals(cutout))return;
        cutout=json;
        if(web!=null)web.evaluateJavascript("window.bunkerHoleChanged&&bunkerHoleChanged()",null);
    }
    private void updateBar(){
        boolean fullPage=compact&&web.getVisibility()==View.VISIBLE;
        boolean ownBar=pageHasClose&&web.getVisibility()==View.VISIBLE;
        bar.setVisibility(waiting||fullPage||ownBar?View.GONE:View.VISIBLE);
    }
    private void show(String text){pageFailed=true;waiting=false;message.setText(text);message.setVisibility(View.VISIBLE);web.setVisibility(View.GONE);updateBar();}
    private boolean local(String url){return !origin.isEmpty()&&(url.equals(origin)||url.startsWith(origin+"/"));}
    private void leaveFullscreen(){
        if(fullscreen==null)return;
        stage.removeView(fullscreen);fullscreen=null;
        if(exitFullscreen!=null)exitFullscreen.onCustomViewHidden();exitFullscreen=null;
        // Back to the way it was held; the sensor takes over again once it has turned.
        setRequestedOrientation(portraitBefore==1?ActivityInfo.SCREEN_ORIENTATION_PORTRAIT:ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
        stage.postDelayed(()->{if(fullscreen==null)setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);},1000);
        systemBars(!compact);
    }
    private void systemBars(boolean show){
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController bars=getWindow().getInsetsController();
            // On its side the page draws under the bars and the hole (applyCompact).
            getWindow().setDecorFitsSystemWindows(!compact);
            if(bars==null)return;
            if(show)bars.show(WindowInsets.Type.systemBars());
            else{bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);bars.hide(WindowInsets.Type.systemBars());}
        }else getWindow().getDecorView().setSystemUiVisibility(show?0:View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
            |(compact?View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_STABLE:0));
    }
    private void back(){if(fullscreen!=null)leaveFullscreen();else if(web.canGoBack())web.goBack();else finish();}
    @android.annotation.SuppressLint("GestureBackNavigation") // API 33+ uses the dispatcher registered above.
    @Override public void onBackPressed(){back();}
    @Override protected void onActivityResult(int code,int result,Intent data){
        super.onActivityResult(code,result,data);
        if(code!=SAVE)return;
        final byte[] png=pending;pending=null;
        if(result!=RESULT_OK||data==null||data.getData()==null||png==null)return;
        try(java.io.OutputStream out=getContentResolver().openOutputStream(data.getData())){
            out.write(png);
            Toast.makeText(this,Texts.t(this,"launcher.archive.picture_saved"),Toast.LENGTH_SHORT).show();
        }catch(Exception e){Toast.makeText(this,Texts.t(this,"launcher.archive.picture_not_saved"),Toast.LENGTH_LONG).show();}
    }
    // Closing ends this process at once: write the page's remembered choices (cookies) out first.
    @Override protected void onPause(){super.onPause();web.onPause();CookieManager.getInstance().flush();}
    private void syncTheme(){
        if(isFinishing()||isDestroyed())return;
        Look next=Look.of(this);
        if(look.dark==next.dark)return;
        look=next;
        look.refreshWeb(this,body,web,message,origin);
        applyCompact(getResources().getConfiguration());
    }
    @Override protected void onResume(){super.onResume();web.onResume();syncTheme();}
    @Override protected void onDestroy(){
        web.destroy();
        super.onDestroy();
        // Python cannot be unloaded, so closing the Archive ends its process; the server reads only, so nothing is lost.
        if(isFinishing())new Handler(Looper.getMainLooper()).post(()->android.os.Process.killProcess(android.os.Process.myPid()));
    }
}
