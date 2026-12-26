package org.veritr1x.bunker;

import android.app.Activity;
import android.content.*;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Locale;

/** Private, on-device tools. Runs beside the service so Unity can fully close. */
public final class ToolsActivity extends ControllerActivity {
    private static boolean webInitialized;
    /** Pod Programs' WebView profile; its folder can be set only once per process. */
    static synchronized void initWebView(){if(!webInitialized){WebView.setDataDirectorySuffix("lunar_tools");webInitialized=true;}}
    private final Handler handler=new Handler(Looper.getMainLooper());
    private WebView web;
    private TextView message;
    private Button close;
    private boolean bound,closing,loaded;
    /** A computer's Pod Programs (RemoteServer): opened through the forwarder, without starting them here. */
    private boolean remote;
    private String origin="",download="";
    private String startPath="/";
    /** A phone on its side: no top bar or system bars, and the page runs under the camera hole. */
    private boolean compact, pageHasClose;
    /** The new design's page brings its own bar: none shows while it loads or closes, only when it cannot open. */
    private boolean waiting;
    private LinearLayout body, bar;
    /** Where the camera hole is, for the page (BunkerShell.cutout(), base.html): JSON, or null. */
    private volatile String cutout="null";
    private ValueCallback<Uri[]> upload;
    private final ServiceConnection connection=new ServiceConnection(){
        public void onServiceConnected(ComponentName name,IBinder binder){}
        public void onServiceDisconnected(ComponentName name){waiting=false;message.setText("> "+Texts.t(ToolsActivity.this,"launcher.tools.stopped"));web.setVisibility(View.GONE);message.setVisibility(View.VISIBLE);updateBar();}
    };
    private final Runnable poll=new Runnable(){public void run(){
        if(closing&&!ServerService.busy&&!ServerService.tools){returnToLauncher();return;}
        if(!closing&&ServerService.tools&&!ServerService.busy&&!ToolsRuntime.url.isEmpty()&&!loaded){
            loaded=true;origin=ToolsRuntime.url;
            setAppearance();
            CookieManager.getInstance().setCookie(origin,"lunar_tools="+ToolsRuntime.token+"; Path=/; HttpOnly; SameSite=Strict",ok->web.loadUrl(origin+startPath));
        }
        if(!loaded||closing)message.setText(Texts.said(ToolsActivity.this,ServerService.detail));
        if(loaded&&!ServerService.tools&&!ServerService.busy&&!closing){loaded=false;waiting=false;web.setVisibility(View.GONE);message.setVisibility(View.VISIBLE);updateBar();message.setText("> "+Texts.t(ToolsActivity.this,"launcher.tools.closed"));}
        handler.postDelayed(this,300);
    }};
    private Look look;
    private void setAppearance(){
        // This WebView profile survives a return to the launcher. Always
        // replace both values, including when switching back to classic.
        CookieManager cookies=CookieManager.getInstance();
        cookies.setCookie(origin,"lunar_theme="+(look.dark?"dark":"light")+"; Path=/; SameSite=Strict");
        cookies.setCookie(origin,"lunar_design="+(MainActivity.newDesign(this)?"new":"classic")+"; Path=/; SameSite=Strict");
    }
    private int dp(int n){return look.dp(n);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        startPath=LauncherHome.path(getIntent().getStringExtra(LauncherHome.DESTINATION));
        look=Look.of(this);look.apply(this);
        waiting=MainActivity.newDesign(this);
        if(Build.VERSION.SDK_INT>=33)getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,this::back);
        initWebView();
        body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setBackground(look.paper());
        // Keep the browser and any draft open across orientation and window-size changes.
        body.setOnApplyWindowInsetsListener((view,insets)->{
            if(compact)view.setPadding(0,0,0,0);
            else view.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            hole(insets);
            return insets;
        });
        bar=new LinearLayout(this);bar.setPadding(dp(18),dp(12),dp(18),dp(4));bar.setGravity(Gravity.CENTER_VERTICAL);body.addView(bar);
        LinearLayout titles=new LinearLayout(this);titles.setOrientation(LinearLayout.VERTICAL);
        TextView caption=look.monoText("BUNKER // POD 042",10,look.mid);caption.setLetterSpacing(.2f);titles.addView(caption);
        TextView title=look.text(Texts.upper(this,Texts.t(this,"pods.menu.title")),22,look.ink);title.setTypeface(null,android.graphics.Typeface.BOLD);title.setLetterSpacing(.28f);titles.addView(title);
        bar.addView(titles,new LinearLayout.LayoutParams(0,-2,1));
        close=look.outlined(Texts.upper(this,Texts.t(this,"common.close")));close.setPadding(dp(16),0,dp(16),0);close.setOnClickListener(v->closeTools());bar.addView(close,new LinearLayout.LayoutParams(-2,dp(44)));
        message=look.monoText("> "+Texts.t(this,"launcher.detail.opening_tools"),13,look.ink);message.setGravity(Gravity.CENTER);message.setPadding(dp(24),dp(24),dp(24),dp(24));body.addView(message,new LinearLayout.LayoutParams(-1,0,1));
        web=new WebView(this);web.setBackgroundColor(look.paper);web.setVisibility(View.GONE);body.addView(web,new LinearLayout.LayoutParams(-1,0,1));
        Look.bindShell(web,()->cutout,this::syncTheme);
        WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){
                // A timeline bar: open the Archive on that summon or event (ArchiveLinks); Back returns here.
                String archive=ArchiveLinks.path(request.getUrl().toString());
                if(archive!=null){startActivity(new Intent(ToolsActivity.this,ArchiveActivity.class).putExtra(ArchiveActivity.PATH,archive));return true;}
                // The page's Close calls the native action in either orientation.
                if(local(request.getUrl().toString())&&"/bunker/close".equals(request.getUrl().getPath())){closeTools();return true;}
                return !local(request.getUrl().toString());
            }
            @Override public void onPageFinished(WebView view,String url){
                if(closing||!local(url))return;
                message.setVisibility(View.GONE);
                // The first page comes in briefly instead of at a stroke. Later ones have their own way in
                // (visual.css). With animations off in the system's settings this takes no time.
                if(web.getVisibility()!=View.VISIBLE){web.setAlpha(0f);web.animate().alpha(1f).setDuration(140).start();}
                web.setVisibility(View.VISIBLE);
                view.evaluateJavascript(LauncherHome.HAS_CLOSE, value->{
                    if(!closing&&!isDestroyed()&&url.equals(view.getUrl())){
                        pageHasClose="true".equals(value);
                        waiting=false;
                        updateBar();
                    }
                });
            }
            @Override public void onReceivedError(WebView view,WebResourceRequest request,WebResourceError error){
                if(!request.isForMainFrame())return;
                pageHasClose=waiting=false;
                web.setVisibility(View.GONE);
                message.setText("> "+Texts.t(ToolsActivity.this,"launcher.tools.could_not_open"));
                message.setVisibility(View.VISIBLE);
                updateBar();
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params){
                if(upload!=null)upload.onReceiveValue(null);upload=callback;
                try{startActivityForResult(params.createIntent(),30);}catch(ActivityNotFoundException e){upload.onReceiveValue(null);upload=null;}
                return true;
            }
        });
        web.setDownloadListener((url,userAgent,disposition,mime,length)->{
            if(!local(url))return;download=url;
            Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(mime==null?"application/octet-stream":mime).addCategory(Intent.CATEGORY_OPENABLE);
            intent.putExtra(Intent.EXTRA_TITLE,URLUtil.guessFileName(url,disposition,mime));startActivityForResult(intent,31);
        });
        setContentView(body);
        applyCompact(getResources().getConfiguration());
        remote=RemoteServer.active(this);
        if(remote){
            final String pages=RemoteServer.pages(this);
            final boolean files=FilesStore.ready(this);
            new Thread(()->{
                // A Lunar Tear server has no Pod Programs: this device's own open, over a copy of the save, when its
                // game files are here; else the forwarder's page stands in for them.
                final boolean own=files&&ownOnLunarTear(pages);
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed())return;
                    if(own){remote=false;startOwn();return;}
                    loaded=true;origin=pages;
                    setAppearance();
                    web.loadUrl(origin+(RemoteServer.host(this).contains("~")?"/":startPath));  // a shared server's page asks for the player first
                });
            },"tools-server").start();
            return;
        }
        startOwn();
    }
    /** This device's own Pod Programs. */
    private void startOwn(){
        bound=bindService(new Intent(this,ServerService.class),connection,BIND_AUTO_CREATE);
        startForegroundService(new Intent(this,ServerService.class).setAction(ServerService.TOOLS));
        handler.postDelayed(poll,300);
    }
    /** Whether the forwarder's programs for a Lunar Tear server answer at pages, with the game's player known or a
     *  copy of the save already here: then this device's own Pod Programs have a save to show. */
    private static boolean ownOnLunarTear(String pages){
        java.net.HttpURLConnection connection=null;
        try{
            connection=(java.net.HttpURLConnection)new java.net.URL(pages+"/bunker/lunar/status").openConnection();
            connection.setConnectTimeout(1500);connection.setReadTimeout(3000);
            if(connection.getResponseCode()!=200||!String.valueOf(connection.getContentType()).startsWith("application/json"))return false;
            try(java.io.InputStream in=connection.getInputStream()){
                byte[] body=new byte[1024];int n=in.read(body);
                if(n<=0)return false;
                org.json.JSONObject status=new org.json.JSONObject(new String(body,0,n,"UTF-8"));
                return status.has("signedIn")&&(status.optBoolean("signedIn")||status.optBoolean("copy"));
            }
        }catch(Exception e){return false;}
        finally{if(connection!=null)connection.disconnect();}
    }
    private void syncTheme(){
        if(isFinishing()||isDestroyed())return;
        Look next=Look.of(this);
        if(look.dark==next.dark)return;
        look=next;
        look.refreshWeb(this,body,web,message,origin);
        applyCompact(getResources().getConfiguration());
    }
    @Override protected void onResume(){super.onResume();syncTheme();}
    @Override public void onConfigurationChanged(android.content.res.Configuration config){
        super.onConfigurationChanged(config);
        applyCompact(config);
    }
    private void applyCompact(android.content.res.Configuration config){
        compact=config.orientation==android.content.res.Configuration.ORIENTATION_LANDSCAPE&&config.screenHeightDp<600&&config.screenWidthDp>=560;
        WindowManager.LayoutParams attrs=getWindow().getAttributes();
        attrs.layoutInDisplayCutoutMode=compact?WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES:WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_DEFAULT;
        getWindow().setAttributes(attrs);
        updateBar();
        systemBars();
        body.requestApplyInsets();
    }
    private void updateBar(){
        bar.setVisibility(waiting||(compact||pageHasClose)&&web.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE);
    }
    /** The full-height layout uses transient system bars. Restore them on return to portrait. */
    private void systemBars(){
        if(Build.VERSION.SDK_INT>=30){
            getWindow().setDecorFitsSystemWindows(!compact);
            WindowInsetsController bars=getWindow().getInsetsController();
            if(bars==null)return;
            if(!compact)bars.show(WindowInsets.Type.systemBars());
            else{bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);bars.hide(WindowInsets.Type.systemBars());}
        }else getWindow().getDecorView().setSystemUiVisibility(!compact?0:View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            |View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
    }
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused&&compact)systemBars();}
    /** The camera hole on the left or right edge, in the page's CSS px; the page asks for it (base.html). */
    private void hole(WindowInsets insets){
        String json=compact?Look.cutout(insets,getResources().getDisplayMetrics().density):"null";
        if(json.equals(cutout))return;
        cutout=json;
        // A phone turned from one side to the other keeps the page; tell it.
        if(web!=null)web.evaluateJavascript("window.bunkerHoleChanged&&bunkerHoleChanged()",null);
    }
    private boolean local(String url){return !origin.isEmpty()&&(url.equals(origin)||url.startsWith(origin+"/"));}
    private void closeTools(){
        if(closing)return;closing=true;waiting=MainActivity.newDesign(this);close.setEnabled(false);message.setText("> "+Texts.t(this,"launcher.tools.closing"));web.setVisibility(View.GONE);message.setVisibility(View.VISIBLE);updateBar();
        if(remote)returnToLauncher();
        else startService(new Intent(this,ServerService.class).setAction(ServerService.CLOSE_TOOLS));
    }
    private void returnToLauncher(){
        // Opened over the second screen, beside a game that plays on: only this screen goes. (When the server was
        // stopped for a change the second screen has closed with it, and the way out below is the right one.)
        if(getIntent().getBooleanExtra(SecondScreenActivity.FROM,false)&&ServerService.running){finish();return;}
        // Python and WebView cannot be unloaded, and this process serves the game next. When the server
        // was stopped for a change, the launcher reopens in a fresh process; when the game played on,
        // this process still serves it and stays.
        if(com.chaquo.python.Python.isStarted()&&!ServerService.running)RestartActivity.restart(this);
        else startActivity(new Intent(this,MainActivity.class).putExtra("manage",true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TOP));
        finish();
    }
    private void back(){if(!closing&&web.canGoBack())web.goBack();else closeTools();}
    @android.annotation.SuppressLint("GestureBackNavigation") // API 33+ uses the dispatcher registered above.
    @Override public void onBackPressed(){back();}
    @Override protected void onDestroy(){
        handler.removeCallbacks(poll);if(upload!=null)upload.onReceiveValue(null);if(bound)unbindService(connection);web.destroy();super.onDestroy();
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==30&&upload!=null){upload.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result,data));upload=null;}
        if(request==31&&result==RESULT_OK&&data!=null&&data.getData()!=null){
            final Uri target=data.getData();final String source=download,cookie=CookieManager.getInstance().getCookie(origin);
            close.setEnabled(false);
            new Thread(()->{
                String feedback=Texts.t(this,"launcher.tools.exported");HttpURLConnection connection=null;
                try{
                    connection=(HttpURLConnection)new URL(source).openConnection();connection.setRequestProperty("Cookie",cookie);connection.setConnectTimeout(15000);connection.setReadTimeout(60000);
                    int code=connection.getResponseCode();
                    if(code!=200)throw new IOException(Texts.t(this,"launcher.tools.export_refused","code",String.valueOf(code)));
                    try(InputStream in=connection.getInputStream();OutputStream out=getContentResolver().openOutputStream(target)){if(out==null)throw new IOException(Texts.t(this,"launcher.tools.cannot_write"));byte[] bytes=new byte[65536];int count;while((count=in.read(bytes))!=-1)out.write(bytes,0,count);}
                }catch(Exception error){feedback=Texts.t(this,"launcher.tools.export_failed","error",Texts.said(this,String.valueOf(error.getMessage())));}finally{if(connection!=null)connection.disconnect();}
                final String text=feedback;runOnUiThread(()->{close.setEnabled(true);Toast.makeText(this,text,Toast.LENGTH_LONG).show();});
            },"tools-export").start();
        }
    }
}
