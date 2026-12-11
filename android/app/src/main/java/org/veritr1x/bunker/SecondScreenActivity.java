package org.veritr1x.bunker;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.ActivityOptions;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.display.DisplayManager;
import android.os.*;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONObject;
import java.io.File;

/** The second screen: on a two-screen handheld (an AYN Thor), the lower display beside the running game. Tabs for
 *  the chapter's map, the fight in progress and the Bunker's own screens (second_runtime.py, second_base.html).
 *  It has a task and a process of its own: Bunker's other screens share the game's task, and showing one of them
 *  on another display would move or cover the game. Its window never takes focus, so keys and the controller
 *  stay with the game. Its pages only read. The process ends when the screen closes. */
public final class SecondScreenActivity extends Activity {
    /** On a screen opened from here (the launcher, Pod Programs, the Archive): closing it only finishes it. */
    static final String FROM="fromSecond";
    /** Which tab to show: "map", "battle" or "bunker". */
    static final String TAB="tab";
    private static final String CLOSE="org.veritr1x.bunker.second.CLOSE";
    private static boolean webInitialized;
    /** A WebView folder can be used by one process at a time: "lunar_tools" is the server's, "lunar_archive" the Archive's. */
    private static synchronized void initWebView(){if(!webInitialized){WebView.setDataDirectorySuffix("lunar_second");webInitialized=true;}}
    /** There while this screen is open: the game writes a fight's values only then (battle_live.c). */
    static File marker(Context context){return new File(FilesStore.data(context),"second.on");}

    /** Opens the second screen on the display the player's choice allows (SecondDisplay), or shows that tab if it
     *  is open. Does nothing on a device with no such display. */
    static void open(Context context,String tab){
        int display=SecondDisplay.find(context);
        if(display==-1){marker(context).delete();return;}   // a marker left by a process Android ended
        Intent intent=new Intent(context,SecondScreenActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).putExtra(TAB,tab);
        ActivityOptions options=ActivityOptions.makeBasic();
        options.setLaunchDisplayId(display);
        try{context.startActivity(intent,options.toBundle());}
        catch(RuntimeException error){android.util.Log.w("LunarTear","The second screen could not open on display "+display,error);}
    }
    /** Opens the second screen beside a game that was just started: once the game's process runs and has had
     *  time to turn its display. Opened in the same moment, the game's display stayed upright with the game drawn
     *  sideways on it (its turn to landscape never finished). Gives up if the game has not started in 20 seconds. */
    static void openWithGame(Context context){
        Context app=context.getApplicationContext();
        android.os.Handler main=new android.os.Handler(android.os.Looper.getMainLooper());
        main.postDelayed(new Runnable(){
            int tries=40;
            @Override public void run(){
                if(gameAlive(app))main.postDelayed(()->{if(gameAlive(app))open(app,"map");},SETTLE_MS);
                else if(--tries>0)main.postDelayed(this,500);
            }
        },500);
    }
    /** How long after the game's process appears its display has turned (well under a second on the emulator). */
    private static final long SETTLE_MS=2500;
    /** Closes the second screen if it is open (from the server's process: a message, it runs in its own). */
    static void close(Context context){context.sendBroadcast(new Intent(CLOSE).setPackage(context.getPackageName()));}
    /** Whether the game's own process runs (the app's main process; Bunker's are named after a colon). */
    static boolean gameAlive(Context context){return gameImportance(context)!=ActivityManager.RunningAppProcessInfo.IMPORTANCE_GONE;}
    /** How far in front the game's process is (RunningAppProcessInfo.importance), or IMPORTANCE_GONE. */
    static int gameImportance(Context context){
        java.util.List<ActivityManager.RunningAppProcessInfo> processes=context.getSystemService(ActivityManager.class).getRunningAppProcesses();
        if(processes==null)return ActivityManager.RunningAppProcessInfo.IMPORTANCE_GONE;
        for(ActivityManager.RunningAppProcessInfo process:processes)
            if(process.uid==android.os.Process.myUid()&&process.processName.equals(context.getPackageName()))return process.importance;
        return ActivityManager.RunningAppProcessInfo.IMPORTANCE_GONE;
    }

    private WebView web;
    private TextView message;
    private Look look;
    private String origin="";
    private boolean pageFailed;
    private final BroadcastReceiver closer=new BroadcastReceiver(){@Override public void onReceive(Context context,Intent intent){finish();}};
    private final DisplayManager.DisplayListener displays=new DisplayManager.DisplayListener(){
        @Override public void onDisplayAdded(int id){}
        @Override public void onDisplayChanged(int id){}
        @Override public void onDisplayRemoved(int id){if(id==shownOn||misplaced())finish();}
    };
    private int shownOn=Display.INVALID_DISPLAY;

    @SuppressWarnings("deprecation")   // Activity.getDisplay() is API 30; this is the window's display on every version
    private int displayId(){return getWindowManager().getDefaultDisplay().getDisplayId();}
    /** Android moves a removed display's tasks to the main one, where this screen would cover the game. */
    private boolean misplaced(){return displayId()==Display.DEFAULT_DISPLAY;}

    @android.annotation.SuppressLint({"SetJavaScriptEnabled","UnspecifiedRegisterReceiverFlag"})
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        // Never the focused window: the game on the other display keeps its keys and its controller.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE);
        look=Look.of(this);look.apply(this);
        if(misplaced()){finish();return;}
        // The game's process keeps the choice it read when it started; this one reads it now. Off since then:
        // nothing opens here, and the game's Bunker button gets the launcher it opened before.
        if(SecondDisplay.find(this)==-1){
            if("bunker".equals(getIntent().getStringExtra(TAB)))launcher();
            finish();return;
        }
        shownOn=displayId();
        initWebView();
        try{FilesStore.data(this).mkdirs();marker(this).createNewFile();}catch(java.io.IOException ignored){}
        if(Build.VERSION.SDK_INT>=33)registerReceiver(closer,new IntentFilter(CLOSE),Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(closer,new IntentFilter(CLOSE));
        getSystemService(DisplayManager.class).registerDisplayListener(displays,new Handler(Looper.getMainLooper()));
        FrameLayout stage=new FrameLayout(this);stage.setBackground(look.paper());
        message=look.monoText("> "+Texts.t(this,"launcher.second.opening"),13,look.ink);message.setGravity(Gravity.CENTER);message.setPadding(look.dp(24),look.dp(24),look.dp(24),look.dp(24));
        stage.addView(message,new FrameLayout.LayoutParams(-1,-1));
        web=new WebView(this);web.setBackgroundColor(look.paper);web.setVisibility(View.GONE);stage.addView(web,new FrameLayout.LayoutParams(-1,-1));
        WebSettings settings=web.getSettings();settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(true);settings.setAllowFileAccess(false);settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){return !local(request.getUrl().toString());}
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){pageFailed=false;}
            @Override public void onPageFinished(WebView view,String url){if(local(url)&&!pageFailed){message.setVisibility(View.GONE);web.setVisibility(View.VISIBLE);}}
            @Override public void onReceivedError(WebView view,WebResourceRequest request,WebResourceError error){if(request.isForMainFrame())show("> "+Texts.t(SecondScreenActivity.this,"launcher.second.could_not_open"));}
        });
        // The Bunker tab's buttons (second_bunker.html).
        web.addJavascriptInterface(new Object(){
            /** Opens the launcher, Pod Programs or the Archive over this screen, in this screen's task. */
            @JavascriptInterface public void open(String name){
                final Class<?> screen="launcher".equals(name)?MainActivity.class:"programs".equals(name)?ToolsActivity.class:"archive".equals(name)?ArchiveActivity.class:null;
                if(screen==null)return;
                runOnUiThread(()->{
                    if(isFinishing())return;
                    Intent intent=new Intent(SecondScreenActivity.this,screen).putExtra(FROM,true);
                    if(screen==MainActivity.class)intent.putExtra("manage",true);
                    startActivity(intent);
                });
            }
            @JavascriptInterface public void close(){runOnUiThread(SecondScreenActivity.this::finish);}
        },"BunkerSecond");
        setContentView(stage);
        // A computer's second screen pages (RemoteServer): opened through the forwarder, without starting them here.
        if(RemoteServer.active(this)){
            origin=RemoteServer.pages(this);
            CookieManager.getInstance().setCookie(origin,"lunar_theme="+(look.dark?"dark":"light")+"; Path=/; SameSite=Strict",ok->show(getIntent()));
            return;
        }
        final File assets=FilesStore.root(this),data=FilesStore.data(this),tools=new File(getFilesDir(),"tools");
        new Thread(()->{
            try{
                if(!Python.isStarted())Python.start(new AndroidPlatform(getApplicationContext()));
                JSONObject server=new JSONObject(Python.getInstance().getModule("second_runtime").callAttr("start",data.getAbsolutePath(),assets.getAbsolutePath(),tools.getAbsolutePath()).toString());
                final String url=server.getString("url"),token=server.getString("token");
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed())return;
                    origin=url;
                    // WebView takes light or dark from the app's theme, not the launcher's choice; tell the page.
                    CookieManager.getInstance().setCookie(origin,"lunar_theme="+(look.dark?"dark":"light")+"; Path=/; SameSite=Strict");
                    CookieManager.getInstance().setCookie(origin,"lunar_second="+token+"; Path=/; HttpOnly; SameSite=Strict",ok->show(getIntent()));
                });
            }catch(Exception|LinkageError error){
                android.util.Log.e("LunarTear","The second screen failed to start",error);
                runOnUiThread(()->show("> "+Texts.t(SecondScreenActivity.this,"launcher.second.could_not_start","error",Texts.said(SecondScreenActivity.this,ServerService.message(error)))));
            }
        },"second-start").start();
    }
    /** Asked for again while open (the game's Bunker button): shows the tab asked for. */
    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);setIntent(intent);if(!origin.isEmpty())show(intent);focusGame();}
    /** Opening on a display makes it the focused one, and this window takes no focus: the game would be left
     *  without any (keys and the controller going nowhere), and Unity draws nothing until it has had focus once.
     *  Bringing the game's task forward on its own display gives it back; this screen stays as it is on its own. */
    private void focusGame(){
        if(Build.VERSION.SDK_INT<29)return;
        new Handler(Looper.getMainLooper()).postDelayed(()->{
            if(isFinishing()||isDestroyed())return;
            // A game the player left for another app on the main display stays behind it.
            if(!SecondDisplay.inFront(gameImportance(this)))return;
            try{
                for(ActivityManager.AppTask task:getSystemService(ActivityManager.class).getAppTasks())
                    if(task.getTaskInfo().taskId!=getTaskId())task.moveToFront();
            }catch(RuntimeException error){android.util.Log.w("LunarTear","The game could not be given the focus back",error);}
        },300);
    }
    /** The launcher over the game on the main display, as the game's Bunker button opens it without a second screen. */
    private void launcher(){
        ActivityOptions options=ActivityOptions.makeBasic();
        options.setLaunchDisplayId(Display.DEFAULT_DISPLAY);
        try{
            startActivity(new Intent(this,MainActivity.class).setAction(Intent.ACTION_VIEW).putExtra("manage",true).putExtra("fromGame",true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_REORDER_TO_FRONT),options.toBundle());
        }catch(RuntimeException error){android.util.Log.w("LunarTear","The launcher could not open",error);}
    }
    private void show(Intent intent){
        String tab=intent.getStringExtra(TAB);
        if(!"battle".equals(tab)&&!"bunker".equals(tab))tab="map";
        web.loadUrl(origin+"/second/"+tab);
    }
    private void show(String text){pageFailed=true;message.setText(text);message.setVisibility(View.VISIBLE);web.setVisibility(View.GONE);}
    private boolean local(String url){return !origin.isEmpty()&&(url.equals(origin)||url.startsWith(origin+"/"));}
    @Override public void onConfigurationChanged(android.content.res.Configuration config){super.onConfigurationChanged(config);if(misplaced())finish();}
    @Override protected void onPause(){super.onPause();if(web!=null)web.onPause();}
    @Override protected void onResume(){super.onResume();if(misplaced()){finish();return;}if(web!=null)web.onResume();focusGame();}
    @Override protected void onDestroy(){
        marker(this).delete();
        if(web!=null){
            unregisterReceiver(closer);
            getSystemService(DisplayManager.class).unregisterDisplayListener(displays);
            web.destroy();
        }
        super.onDestroy();
        // Python cannot be unloaded, so closing the screen ends its process; its pages read only, so nothing is lost.
        if(isFinishing())new Handler(Looper.getMainLooper()).post(()->android.os.Process.killProcess(android.os.Process.myPid()));
    }
}
