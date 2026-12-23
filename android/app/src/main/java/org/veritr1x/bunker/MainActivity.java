package org.veritr1x.bunker;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONObject;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public final class MainActivity extends ControllerActivity {
    private static final int ASSETS=10, MASTER=11, BACKUP=12, SAVE=13, ARCHIVE=14, LINK=15, LOGS=16;
    // Set while the player turns on All files access for "use in place".
    private boolean awaitingAccess;
    private boolean pickingFile;
    private Look look;
    private LauncherHome home;
    private boolean homeStale;  // an import or data update has changed what the overview shows
    private String homeState="stopped";
    private final Handler handler=new Handler(Looper.getMainLooper());
    private TextView status,detail,files,save,archiveLine,progressText;
    // The Archive's index, checked once per launcher process (and built then if missing or out of date):
    // before the game starts, or when the launcher opens from the game. Static, so a launcher opened from
    // the game's Bunker button (a new screen in the same process) shows the result instead of NOT CHECKED.
    private static volatile boolean indexChecked=false,indexing=false,openedWhileIndexing=false;
    private static volatile String indexText=Said.text("launcher.index.not_checked");  // the state (a reference)
    private static volatile String indexDetail="";  // Python's step or error, as it is
    private Button assetButton,play;
    private View pods,archive;
    // Updates (Updater.java keeps their state, so it survives the screen being recreated).
    private LinearLayout updatePanel;
    /** A phone on its side: a shorter top bar, tighter rows, no footer. */
    private boolean compact;
    /** The words this screen was built with (Texts.generation): another language rebuilds it. */
    private int shownGeneration;
    private TextView updateText;
    private Button updateButton,updateWeb,updateLater,updateSkip;
    private ProgressBar progress;
    private Look.Segments bar;
    private int permille=-1;
    private String last="";
    private boolean running=false,busy=false,tools=false,bound=false,autoAttempted=false,launchWhenReady=true,foreground=false;
    /** ⋮ Server names a computer (RemoteServer): its server, save, game files and Archive are used, not this device's. */
    private boolean remote;
    private String serverState="stopped",serverDetail="";
    private Messenger service;
    private final Messenger replies=new Messenger(new Handler(Looper.getMainLooper(),message->{
        Bundle b=message.getData();running=b.getBoolean("running");busy=b.getBoolean("busy");tools=b.getBoolean("tools");permille=b.getInt("permille",-1);serverState=b.getString("state","");serverDetail=b.getString("detail","");
        refresh();
        if(message.what==2) displayLog(b.getString("native","{}"));
        if(message.what==3) showServerCheck(b.getString("selftest",""));
        // A running server can answer before the release check. Hold both
        // automatic paths until there is no offer or the player dismisses it.
        // DEPLOY explicitly sets autoAttempted and remains available.
        if(foreground&&!autoAttempted&&Updater.waitForAutoDeploy(this))return true;
        if(foreground&&running&&!tools&&launchWhenReady){launchWhenReady=false;launchAfterIndex();}
        else if(foreground&&!busy&&!running&&!tools&&!autoAttempted&&(remote||FilesStore.ready(this))){autoAttempted=true;run(ServerService.START,null);}
        return true;
    }));
    private final ServiceConnection connection=new ServiceConnection(){
        public void onServiceConnected(ComponentName name,IBinder binder){service=new Messenger(binder);query(1);}
        public void onServiceDisconnected(ComponentName name){service=null;running=false;busy=false;serverState="stopped";serverDetail="";refresh();}
    };
    private void query(int code){if(service==null)return;Message m=Message.obtain(null,code);m.replyTo=replies;try{service.send(m);}catch(RemoteException ignored){}}

    private final Runnable tick=new Runnable(){public void run(){query(1);refresh();handler.postDelayed(this,700);}};
    private int dp(int n){return look.dp(n);}
    private AlertDialog.Builder dialog(){
        return new AlertDialog.Builder(this,look.dark?android.R.style.Theme_DeviceDefault_Dialog_Alert:android.R.style.Theme_DeviceDefault_Light_Dialog_Alert) {
            @Override public AlertDialog create() {
                AlertDialog dialog = super.create();
                DisplayPatch.controlDialog(MainActivity.this, dialog);
                return dialog;
            }
        };
    }
    private LinearLayout panel(){
        LinearLayout p=new LinearLayout(this);p.setOrientation(LinearLayout.VERTICAL);p.setBackground(look.frame());
        int pad=look.framePadding();p.setPadding(pad,pad-dp(4),pad,pad-dp(4));return p;
    }
    /** One LABEL  value row of a panel; a button in the row sits at the far right. */
    /** A row in a panel that opens something: its name and a chevron. */
    private View link(LinearLayout panel,String name,View.OnClickListener open){
        LinearLayout r=new LinearLayout(this);r.setGravity(Gravity.CENTER_VERTICAL);r.setMinimumHeight(dp(compact?40:48));int v=dp(compact?2:4);r.setPadding(dp(4),v,dp(4),v);
        r.setBackground(new RippleDrawable(ColorStateList.valueOf(look.line),null,new android.graphics.drawable.ColorDrawable(0xffffffff)));
        LinearLayout words=new LinearLayout(this);words.setOrientation(LinearLayout.VERTICAL);
        TextView title=look.monoText(name,13,look.ink);title.setLetterSpacing(.12f);title.setTypeface(null,Typeface.BOLD);words.addView(title);
        r.addView(words,new LinearLayout.LayoutParams(0,-2,1));
        TextView chevron=look.text("›",22,look.ink);r.addView(chevron);
        r.setOnClickListener(open);r.setFocusable(true);
        r.setAccessibilityDelegate(new View.AccessibilityDelegate(){@Override public void onInitializeAccessibilityNodeInfo(View host,android.view.accessibility.AccessibilityNodeInfo info){super.onInitializeAccessibilityNodeInfo(host,info);info.setClassName(Button.class.getName());}});
        panel.addView(r,new LinearLayout.LayoutParams(-1,-2));
        return r;
    }
    /** A [ HEADER ] and its panel, with gapAfter dp below. */
    private void block(LinearLayout parent,String header,View panel,int gapAfter){block(parent,header,null,panel,gapAfter);}
    private void block(LinearLayout parent,String header,TextView info,View panel,int gapAfter){
        LinearLayout.LayoutParams hp=new LinearLayout.LayoutParams(-1,-2);hp.setMargins(0,0,0,dp(compact?6:8));parent.addView(look.header(header,info),hp);
        LinearLayout.LayoutParams pp=new LinearLayout.LayoutParams(-1,-2);pp.setMargins(0,0,0,dp(gapAfter));parent.addView(panel,pp);
    }
    private void row(LinearLayout panel,String label,View... values){
        LinearLayout r=new LinearLayout(this);r.setGravity(Gravity.CENTER_VERTICAL);r.setMinimumHeight(dp(compact?34:40));
        TextView name=look.monoText(label,11,look.mid);name.setLetterSpacing(.1f);r.addView(name,new LinearLayout.LayoutParams(dp(104),-2));
        for(View v:values){
            if(v instanceof Button){r.addView(new View(this),new LinearLayout.LayoutParams(0,1,1));r.addView(v,new LinearLayout.LayoutParams(-2,dp(40)));}
            else if(v instanceof ProgressBar){LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(dp(18),dp(18));p.setMargins(dp(10),0,0,0);r.addView(v,p);}
            else r.addView(v,new LinearLayout.LayoutParams(-2,-2));
        }
        panel.addView(r,new LinearLayout.LayoutParams(-1,-2));
    }
    /** The Archive line: its state (a Said reference, words now) in capitals. */
    private String indexShown(){return Texts.upper(this,Texts.said(this,indexText))+(indexDetail.isEmpty()?"":" · "+indexDetail);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        look=Look.of(this);look.apply(this);
        remote=RemoteServer.active(this);
        shownGeneration=Texts.generation(this);
        addMenuShortcut();
        // Auto deploy off (⋮ menu): opened as "manage" is, the launcher stays until DEPLOY.
        boolean manage=getIntent().getBooleanExtra("manage",false)||!autoDeploy(this);
        autoAttempted=state!=null?state.getBoolean("attempted"):manage;
        launchWhenReady=state!=null?state.getBoolean("launch"):!manage;
        ScrollView scroll=classicPage();
        FrameLayout pages=new FrameLayout(this);
        pages.setBackground(look.paper());
        pages.setOnApplyWindowInsetsListener((view,insets)->{view.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());return insets;});
        pages.addView(scroll,new FrameLayout.LayoutParams(-1,-1));
        home=new LauncherHome(this,pages,scroll,look,this::openFromHome);
        home.visibilityChanged=this::renderUpdate;
        setContentView(pages);
        if(Build.VERSION.SDK_INT>=33)getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
            android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,this::back);
        refresh();
        if(state==null&&Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},20);
        try{FilesStore.recover(this);}catch(Exception e){serverDetail=ServerService.message(e);}
        new Thread(()->{try{FilesStore.ensureBootstrap(this);}catch(Exception ignored){}runOnUiThread(()->{last="";refresh();});},"bootstrap").start();
        if(state==null&&Updater.INSTALL_RESULT.equals(getIntent().getAction())){Intent result=getIntent();setIntent(new Intent());String message=Updater.installResult(this,result);if(message!=null)updateFailed(message);}
    }
    // Keep the same WebView, scroll position and open System panel on rotation.
    // Only the native fallback needs a different view hierarchy for its two columns.
    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config);
        if(home==null)return;
        home.replaceClassicPage(classicPage());
        last="";
        renderUpdate();
        refresh();
    }
    @Override protected void onDestroy() {
        if(home!=null){home.clear();home=null;}
        super.onDestroy();
    }
    private ScrollView classicPage(){
        // A screen on its side with room for two columns puts the panels side
        // by side; a short one (a phone) also tightens and drops the footer.
        android.content.res.Configuration config=getResources().getConfiguration();
        boolean twoColumns=config.orientation==android.content.res.Configuration.ORIENTATION_LANDSCAPE&&config.screenWidthDp>=600;
        compact=twoColumns&&config.screenHeightDp<600;
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackground(look.paper());
        FrameLayout frame=new FrameLayout(this);scroll.addView(frame,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);body.setPadding(dp(18),dp(compact?4:18),dp(18),dp(compact?6:0));
        frame.addView(body,new FrameLayout.LayoutParams(Math.min(getResources().getDisplayMetrics().widthPixels,dp(twoColumns?960:520)),-1,Gravity.CENTER_HORIZONTAL));
        // Top bar: where you are, and the options.
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout titles=new LinearLayout(this);titles.setOrientation(LinearLayout.VERTICAL);
        TextView caption=look.monoText("LUNAR TEAR // 127.0.0.1",10,look.mid);caption.setLetterSpacing(.2f);titles.addView(caption);
        TextView title=look.text("BUNKER",compact?18:22,look.ink);title.setTypeface(null,Typeface.BOLD);title.setLetterSpacing(.28f);titles.addView(title);
        top.addView(titles,new LinearLayout.LayoutParams(0,-2,1));
        Button more=look.outlined("⋮");more.setTextSize(20);more.setLetterSpacing(0);more.setPadding(0,0,0,0);more.setContentDescription(Texts.t(this,"launcher.main.options"));more.setOnClickListener(this::showOptions);
        top.addView(more,new LinearLayout.LayoutParams(dp(compact?36:44),dp(compact?36:44)));
        // Over the second screen there is no game to go back to on this display: a way to close.
        if(fromSecond()){Button close=look.outlined(Texts.upper(this,Texts.t(this,"common.close")));close.setPadding(dp(14),0,dp(14),0);close.setOnClickListener(v->finish());LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-2,dp(compact?36:44));cp.setMargins(dp(8),0,0,0);top.addView(close,cp);}
        LinearLayout.LayoutParams tp=new LinearLayout.LayoutParams(-1,-2);tp.setMargins(0,0,0,dp(compact?12:20));body.addView(top,tp);
        // [ UPDATE ]: shown when a newer Bunker is released. Two rows: the message with WHAT'S NEW,
        // then UPDATE (or WEB BUILDER when this app can't update itself), LATER and SKIP.
        updatePanel=panel();updatePanel.setVisibility(View.GONE);
        LinearLayout updateLine=new LinearLayout(this);updateLine.setGravity(Gravity.CENTER_VERTICAL);
        updateText=look.monoText("",12,look.ink);updateLine.addView(updateText,new LinearLayout.LayoutParams(0,-2,1));
        TextView notes=look.monoText(Texts.upper(this,Texts.t(this,"launcher.main.whats_new"))+" ›",11,look.ink);notes.setLetterSpacing(.12f);notes.setTypeface(null,Typeface.BOLD);
        notes.setPadding(dp(8),dp(8),0,dp(8));notes.setOnClickListener(v->{if(Updater.current!=null)openUrl(Updater.current.notes);});
        updateLine.addView(notes);
        LinearLayout.LayoutParams um=new LinearLayout.LayoutParams(-1,-2);um.setMargins(0,dp(2),0,dp(8));updatePanel.addView(updateLine,um);
        LinearLayout actions=new LinearLayout(this);
        updateButton=look.solid(Texts.upper(this,Texts.t(this,"launcher.main.update")));updateButton.setTextSize(13);updateButton.setLetterSpacing(.16f);updateButton.setPadding(dp(8),0,dp(8),0);
        updateButton.setOnClickListener(v->{if(Updater.updating()){if(Updater.cancellable())Updater.cancelled=true;}else startUpdate();});
        updateWeb=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.web_builder")));updateWeb.setOnClickListener(v->openUrl(Updater.WEB_BUILDER));
        updateLater=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.later")));updateLater.setOnClickListener(v->{Updater.later=true;renderUpdate();});
        updateSkip=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.skip")));updateSkip.setOnClickListener(v->{if(Updater.current!=null)Updater.skipped(this,Updater.current.version);renderUpdate();});
        for(Button b:new Button[]{updateButton,updateWeb,updateLater,updateSkip}){
            boolean wide=b==updateButton||b==updateWeb;
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(40),wide?2:1);lp.setMargins(0,0,dp(6),dp(4));actions.addView(b,lp);
        }
        ((LinearLayout.LayoutParams)updateSkip.getLayoutParams()).setMargins(0,0,0,dp(4));
        updatePanel.addView(actions);
        LinearLayout.LayoutParams upp=new LinearLayout.LayoutParams(-1,-2);upp.setMargins(0,0,0,dp(compact?12:20));body.addView(updatePanel,upp);
        // [ SYSTEM ]: game files, Lunar Tear and save.
        LinearLayout system=panel();
        files=look.chip();assetButton=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.choose")));assetButton.setContentDescription(Texts.t(this,"launcher.main.choose_files_hint"));assetButton.setOnClickListener(v->chooseAssets());
        row(system,Texts.upper(this,Texts.t(this,"launcher.main.game_files")),files,look.info(Texts.t(this,"launcher.main.game_files"),Texts.t(this,"launcher.main.game_files_info")),assetButton);
        status=look.chip();progress=new ProgressBar(this);progress.setIndeterminateTintList(ColorStateList.valueOf(look.ink));
        row(system,Texts.upper(this,Texts.t(this,"launcher.main.lunar_tear")),status,progress);
        save=look.monoText("",13,look.ink);row(system,Texts.upper(this,Texts.t(this,"launcher.main.save")),save,look.info(Texts.t(this,"launcher.main.save"),Texts.t(this,"launcher.main.save_info")));
        archiveLine=look.monoText(indexShown(),13,look.ink);row(system,Texts.upper(this,Texts.t(this,"launcher.main.archive")),archiveLine);
        // A computer's server: the game files are imported and the Archive's index is built there.
        if(remote){((View)assetButton.getParent()).setVisibility(View.GONE);((View)archiveLine.getParent()).setVisibility(View.GONE);}
        bar=new Look.Segments(look);LinearLayout.LayoutParams barParams=new LinearLayout.LayoutParams(-1,dp(14));barParams.setMargins(0,dp(10),0,dp(6));system.addView(bar,barParams);
        progressText=look.monoText("",12,look.ink);system.addView(progressText);
        // [ PLAY ]: what happens next, and Deploy.
        LinearLayout launch=panel();
        detail=look.monoText("",12,look.ink);LinearLayout.LayoutParams dp1=new LinearLayout.LayoutParams(-1,-2);dp1.setMargins(0,dp(compact?2:6),0,dp(compact?8:12));launch.addView(detail,dp1);
        play=look.solid(Texts.upper(this,Texts.t(this,"launcher.main.deploy"))+"  ▶");play.setContentDescription(Texts.t(this,"launcher.main.deploy_hint"));
        play.setOnClickListener(v->{launchWhenReady=true;autoAttempted=true;if(running){launchWhenReady=false;if(remote)syncThenOpen();else openGame();}else run(ServerService.START,null);});
        LinearLayout.LayoutParams bp2=new LinearLayout.LayoutParams(-1,dp(compact?48:56));bp2.setMargins(0,0,0,dp(6));launch.addView(play,bp2);
        if(twoColumns){
            // On its side: System on the left; Play and the two programs on the right,
            // both columns ending level. The programs are rows in one panel, each with
            // what it holds, instead of two boxed buttons.
            LinearLayout links=panel();
            pods=link(links,Texts.upper(this,Texts.t(this,"launcher.main.pod_programs")),v->onOption(8));pods.setContentDescription(Texts.t(this,"launcher.main.open_pods_hint"));
            ((LinearLayout)pods).addView(podsInfo(),((LinearLayout)pods).getChildCount()-1);
            View rule=new View(this);rule.setBackgroundColor(look.line);links.addView(rule,new LinearLayout.LayoutParams(-1,1));
            archive=link(links,Texts.upper(this,Texts.t(this,"launcher.main.archive")),v->startActivity(screen(ArchiveActivity.class)));archive.setContentDescription(Texts.t(this,"launcher.main.open_archive_hint"));
            LinearLayout left=new LinearLayout(this);left.setOrientation(LinearLayout.VERTICAL);
            LinearLayout right=new LinearLayout(this);right.setOrientation(LinearLayout.VERTICAL);
            block(left,Texts.t(this,"launcher.main.system"),system,0);
            ((LinearLayout.LayoutParams)system.getLayoutParams()).height=0;((LinearLayout.LayoutParams)system.getLayoutParams()).weight=1;
            block(right,Texts.t(this,"launcher.main.play"),launch,compact?10:20);
            block(right,Texts.t(this,"launcher.main.programs"),links,0);
            LinearLayout columns=new LinearLayout(this);
            LinearLayout.LayoutParams lc=new LinearLayout.LayoutParams(0,-1,1);lc.setMargins(0,0,dp(18),0);columns.addView(left,lc);
            columns.addView(right,new LinearLayout.LayoutParams(0,-2,1));
            body.addView(columns,new LinearLayout.LayoutParams(-1,-2));
        }else{
            // [ POD PROGRAMS ]: the save editors and content choices, one tap away.
            LinearLayout programs=panel();
            Button podsButton=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.open"))+"  ›");podsButton.setTextSize(13);podsButton.setContentDescription(Texts.t(this,"launcher.main.open_pods_hint"));
            podsButton.setOnClickListener(v->onOption(8));pods=podsButton;
            LinearLayout.LayoutParams pb=new LinearLayout.LayoutParams(-1,dp(48));pb.setMargins(0,dp(6),0,dp(6));programs.addView(podsButton,pb);
            // [ ARCHIVE ]: story, records, characters, pictures, movies and music, read from the game files. The game keeps running.
            LinearLayout records=panel();
            Button archiveButton=look.outlined(Texts.upper(this,Texts.t(this,"launcher.main.open"))+"  ›");archiveButton.setTextSize(13);archiveButton.setContentDescription(Texts.t(this,"launcher.main.open_archive_hint"));
            archiveButton.setOnClickListener(v->startActivity(screen(ArchiveActivity.class)));archive=archiveButton;
            LinearLayout.LayoutParams rb=new LinearLayout.LayoutParams(-1,dp(48));rb.setMargins(0,dp(6),0,dp(6));records.addView(archiveButton,rb);
            block(body,Texts.t(this,"launcher.main.system"),system,20);
            block(body,Texts.t(this,"launcher.main.play"),launch,20);
            block(body,Texts.t(this,"launcher.main.pod_programs"),podsInfo(),programs,20);
            block(body,Texts.t(this,"launcher.main.archive"),records,0);
        }
        body.addView(new View(this),new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(-1,-2);fp.setMargins(0,dp(compact?16:28),0,0);body.addView(look.footer(),fp);
        return scroll;
    }
    /** Long-pressing the app icon offers "Bunker menu": this screen, without starting the game. */
    private void addMenuShortcut(){
        android.content.pm.ShortcutManager shortcuts=getSystemService(android.content.pm.ShortcutManager.class);
        if(shortcuts==null)return;
        Intent open=new Intent(this,MainActivity.class).setAction(Intent.ACTION_VIEW).putExtra("manage",true).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        android.content.pm.ShortcutInfo menu=new android.content.pm.ShortcutInfo.Builder(this,"bunker-menu")
            .setShortLabel(Texts.t(this,"launcher.shortcut.label")).setLongLabel(Texts.t(this,"launcher.shortcut.long_label"))
            .setIcon(Look.shortcutEmblem(this)).setIntent(open).build();
        try{shortcuts.setDynamicShortcuts(java.util.Collections.singletonList(menu));}catch(RuntimeException ignored){}  // e.g. rate-limited
    }
    @Override public void onResume(){super.onResume();
        // A language chosen in Pod Programs: build the screen again in it (the shortcut too).
        if(Texts.generation(this)!=shownGeneration){recreate();return;}
        // Pod Programs or Archive may have changed the theme in another process.
        if(Look.of(this).dark!=look.dark){recreate();return;}
        foreground=true;last="";
        Updater.listener=this::renderUpdate;renderUpdate();Updater.check(this,r->renderUpdate());
        if(awaitingAccess){awaitingAccess=false;if(FilesStore.canUseInPlace())chooseFolder(LINK);}
        bound=bindService(new Intent(this,ServerService.class),connection,BIND_AUTO_CREATE);
        tick.run(); // Choose the page before the first frame, including on return.
    }
    @Override protected void onNewIntent(Intent intent){
        super.onNewIntent(intent);setIntent(intent);
        if(Updater.INSTALL_RESULT.equals(intent.getAction())){
            setIntent(new Intent());  // handled once, not again if the screen is recreated
            String message=Updater.installResult(this,intent);
            if(message!=null)updateFailed(message);
            return;
        }
        boolean manage=intent.getBooleanExtra("manage",false)||!autoDeploy(this);
        autoAttempted=manage;launchWhenReady=!manage;
        query(1);
    }
    @Override public void onPause(){foreground=false;Updater.listener=null;handler.removeCallbacks(tick);if(bound){unbindService(connection);bound=false;service=null;}super.onPause();}
    @Override protected void onSaveInstanceState(Bundle out){out.putBoolean("attempted",autoAttempted);out.putBoolean("launch",launchWhenReady);super.onSaveInstanceState(out);}
    private void refresh(){
        boolean hasAssets=FilesStore.list(this).length()>0,hasMaster=FilesStore.master(this).length()>0,ready=remote||hasAssets&&hasMaster;
        boolean checking=ready&&!autoAttempted&&Updater.checkingForLaunch();
        String key=serverState+serverDetail+busy+running+tools+hasAssets+hasMaster+permille+checking+Texts.language(this);
        if(archiveLine!=null&&!indexShown().contentEquals(archiveLine.getText()))archiveLine.setText(indexShown());
        // Opened from the game: no launch step checks the index, so check it now (built in the background if needed).
        if(!remote&&!indexChecked&&!indexing&&!launchWhenReady&&!tools&&FilesStore.ready(this))checkIndex(false);
        String alert=ServerService.alert;
        if(alert!=null&&!isFinishing()){ServerService.alert=null;dialog().setTitle(Texts.t(this,"launcher.files_dialog.link_title")).setMessage(Texts.said(this,alert)).setPositiveButton(Texts.t(this,"common.ok"),null).show();}
        if(key.equals(last)){refreshHome(ready);return;}last=key;
        boolean importing=busy&&"importing_files".equals(serverState);
        if(importing)look.chip(files,Texts.upper(this,Texts.t(this,"launcher.chip.importing")),look.chip,look.ink);
        else if(hasAssets)look.chip(files,Texts.upper(this,Texts.t(this,"launcher.chip.ready")),look.ok,look.onOk);
        else look.chip(files,Texts.upper(this,Texts.t(this,"launcher.chip.no_files")),look.chip,look.ink);
        assetButton.setText(hasAssets?Texts.upper(this,Texts.t(this,"launcher.main.change")):Texts.upper(this,Texts.t(this,"launcher.main.choose")));assetButton.setVisibility(running?View.GONE:View.VISIBLE);assetButton.setEnabled(!busy&&!running&&!tools);assetButton.setAlpha(assetButton.isEnabled()?1f:.45f);
        boolean attention="needs_attention".equals(serverState);
        String chip=tools?"pods_open":"stopping".equals(serverState)&&busy?"stopping":running?"running":"starting".equals(serverState)&&busy?"starting":attention?"not_running":ready?"standing_by":"waiting_for_files";
        String state=Texts.upper(this,Texts.t(this,"launcher.chip."+chip));
        if(running&&!tools)look.chip(status,state,look.ok,look.onOk);
        else if(attention)look.chip(status,state,look.alert,look.paper);
        else look.chip(status,state,look.chip,look.ink);
        File db=new File(FilesStore.data(this),"game.db");
        save.setText(remote?RemoteServer.host(this):db.isFile()?"game.db"+" · "+Texts.size(this,db.length()):Texts.t(this,"launcher.main.no_save"));
        boolean measured=importing&&permille>=0;
        // A measured copy shows the bar with time left; anything else, the spinner.
        progress.setVisibility(busy&&!measured?View.VISIBLE:View.GONE);
        bar.setVisibility(measured?View.VISIBLE:View.GONE);
        if(measured)bar.setPermille(permille);
        progressText.setVisibility(importing?View.VISIBLE:View.GONE);
        progressText.setText(importing?(measured?Texts.t(this,"launcher.progress.percent","n",Texts.number(this,permille/10))+" · ":"")+Texts.said(this,serverDetail):"");
        play.setEnabled(!busy&&!tools&&ready);play.setAlpha(play.isEnabled()?1f:.45f);
        // A computer's pages open through the forwarder, there while Lunar Tear runs.
        pods.setEnabled(!busy&&(remote?running:ready));pods.setAlpha(pods.isEnabled()?1f:.45f);
        archive.setEnabled(!busy&&!RemoteServer.host(this).contains("~")&&(remote?running:ready));archive.setAlpha(archive.isEnabled()?1f:.45f);
        String message="";
        boolean warning=attention||"cancelled".equals(serverState);
        if(warning)message=Texts.said(this,serverDetail);
        else if(importing)message=Texts.t(this,"launcher.main.keep_open");
        else if(busy&&!"starting".equals(serverState)&&!"stopping".equals(serverState))message=Texts.said(this,serverDetail);
        else if("saves_exported".equals(serverState)||"save_imported".equals(serverState))message=Texts.said(this,serverDetail);
        else if(!remote&&hasAssets&&!hasMaster){message=Texts.t(this,"launcher.main.import_master");warning=true;}
        else if(!remote&&!hasAssets&&FilesStore.linkedFolder(this)!=null){warning=true;message=FilesStore.canUseInPlace()?Texts.t(this,"launcher.main.folder_missing","folder",FilesStore.linkedFolder(this)):Texts.t(this,"launcher.main.folder_access");}
        else if("stopped".equals(serverState)&&!serverDetail.isEmpty())message=Texts.said(this,serverDetail);
        if(message.isEmpty())message=tools?Texts.t(this,"launcher.main.close_pods_first"):"";
        if(message.isEmpty()&&checking)message=Texts.t(this,"launcher.menu.checking_updates");
        detail.setText(warning?"> "+message:message);detail.setVisibility(message.isEmpty()?View.GONE:View.VISIBLE);detail.setTextColor(warning?look.alert:look.ink);
        refreshHome(ready);
    }
    /** The overview stays through every state, showing an import in its banner and the rest as a notice. */
    private void refreshHome(boolean ready) {
        if (home == null || !foreground) return;
        boolean importing = busy && "importing_files".equals(serverState);
        // What these change is drawn once they end; the page shown until then stays.
        if (importing || busy && ("importing_save".equals(serverState) || Said.text("launcher.detail.updating_data").equals(serverDetail))) homeStale = true;
        // A short import can begin and end between two status messages.
        if (!serverState.equals(homeState) && ("import_complete".equals(serverState) || "save_imported".equals(serverState))) homeStale = true;
        homeState = serverState;
        if (!busy && homeStale) { homeStale = false; home.reload(); }
        home.task(importing ? importBanner() : null);
        home.refresh(newDesign(this), busy && "starting".equals(serverState) ? Texts.t(this,"launcher.chip.starting") : "",
            RemoteServer.host(this), ready, busy, running && getIntent().getBooleanExtra("fromGame",false), fromSecond(),
            assetButton.isEnabled() && !remote,play.isEnabled(),pods.isEnabled(),archive.isEnabled(),
            remote ? "" : files.getText(),status.getText(),save.getText(),remote ? "" : archiveLine.getText(),importing ? "" : detail.getText());
    }
    /** The import's progress as the overview banner's text, with Cancel (as ⋮ offers). */
    private JSONObject importBanner() {
        try {
            JSONObject banner = new JSONObject().put("title",Texts.t(this,"launcher.chip.importing")).put("working",true)
                .put("detail",Texts.said(this,serverDetail)+"\n"+Texts.t(this,"launcher.main.keep_open"))
                .put("actions",new JSONObject().put("cancel",Texts.t(this,"common.cancel")));
            if (permille >= 0) banner.put("progress",permille/10);
            return banner;
        } catch (org.json.JSONException e) { return null; }
    }

    private void openFromHome(String action) {
        if (!foreground || !home.visible()) return;
        if ("update-cancel".equals(action) && busy && "importing_files".equals(serverState)) { onOption(1); return; }
        if (action.startsWith("update-")) { updateFromHome(action.substring(7)); return; }
        if (busy && !"options".equals(action)) return; // Options still offers Cancel.
        switch (action) {
            case "deploy":
                if (play.isEnabled()) {
                    if (running && getIntent().getBooleanExtra("fromGame",false)) openGame(true);
                    else play.performClick();
                }
                break;
            case "files": if (assetButton.isEnabled()) assetButton.performClick(); break;
            case "archive": if (archive.isEnabled()) archive.performClick(); break;
            case "options": showOptions(play); break;
            case "theme": chooseDisplay(); break;
            case "server": chooseServer(); break;
            case "close": if (fromSecond()) finish(); break;
            case "programs": if (pods.isEnabled()) pods.performClick(); break;
            default:
                if (pods.isEnabled() && !"/".equals(LauncherHome.path(action))) {
                    autoAttempted=true;
                    launchWhenReady=false;
                    startActivity(screen(ToolsActivity.class).putExtra(LauncherHome.DESTINATION,action));
                }
        }
    }

    private void back() {
        if (home != null && home.visible()) home.back(super::onBackPressed);
        else super.onBackPressed();
    }
    @android.annotation.SuppressLint("GestureBackNavigation") // API 33+ uses the dispatcher registered above.
    @Override public void onBackPressed() { back(); }
    @Override protected void onStop() {
        if (home != null && !pickingFile) home.clear();
        super.onStop();
    }

    // Cancelling the system picker should return to the same page and scroll position.
    private void openPicker(Intent intent, int code) {
        pickingFile = true;
        startActivityForResult(intent, code);
    }

    private void chooseAssets(){
        dialog().setTitle(Texts.t(this,"launcher.files_dialog.title"))
            .setItems(new String[]{Texts.t(this,"launcher.files_dialog.copy"),Texts.t(this,"launcher.files_dialog.in_place"),Texts.t(this,"launcher.files_dialog.archive"),Texts.t(this,"launcher.files_dialog.link")},(dialog,which)->{
                if(which==0)chooseFolder(ASSETS);
                else if(which==1)useInPlace();
                else if(which==3)chooseLink();
                // The resource dump's .7z can be chosen directly; only revision 0 is unpacked.
                else{Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);openPicker(i,ARCHIVE);}
            }).show();
    }
    /** Downloads the game files from a pasted link. The last link is offered again, so a stopped download continues. */
    private void chooseLink(){
        android.content.SharedPreferences prefs=getSharedPreferences("launcher",MODE_PRIVATE);
        android.widget.EditText field=new android.widget.EditText(this);
        field.setSingleLine(true);
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);
        field.setText(prefs.getString("gameFilesLink",""));
        field.setSelectAllOnFocus(true);
        android.widget.FrameLayout box=new android.widget.FrameLayout(this);
        int pad=(int)(20*getResources().getDisplayMetrics().density);
        box.setPadding(pad,pad/2,pad,0);
        box.addView(field);
        // A stopped download's kept part is said here, where continuing it is chosen.
        long kept=FilesStore.linkPartial(this);
        String hint=Texts.t(this,"launcher.files_dialog.link_hint");
        if(kept>0)hint+="\n\n"+Texts.t(this,"launcher.files.link_partial","size",Texts.size(this,kept));
        dialog().setTitle(Texts.t(this,"launcher.files_dialog.link_title"))
            .setMessage(hint)
            .setView(box)
            .setNegativeButton(Texts.t(this,"common.cancel"),null)
            .setPositiveButton(Texts.t(this,"launcher.files_dialog.download"),(d,w)->{
                String url=field.getText().toString().trim();
                String lower=url.toLowerCase(java.util.Locale.ROOT);
                if(!lower.startsWith("http://")&&!lower.startsWith("https://")){
                    dialog().setTitle(Texts.t(this,"launcher.files_dialog.link_title")).setMessage(Texts.t(this,"launcher.files.bad_link")).setPositiveButton(Texts.t(this,"common.ok"),null).show();
                    return;
                }
                prefs.edit().putString("gameFilesLink",url).apply();
                run(ServerService.URL,Uri.parse(url));
            }).show();
    }
    private void chooseFolder(int code){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);openPicker(i,code);
    }
    /** Uses an extracted folder where it is, saving 21 GB. Needs All files access, which only Settings can grant. */
    private void useInPlace(){
        if(Build.VERSION.SDK_INT<30){dialog().setTitle(Texts.t(this,"launcher.in_place.title")).setMessage(Texts.t(this,"launcher.in_place.old_android")).setPositiveButton(Texts.t(this,"common.ok"),null).show();return;}
        if(FilesStore.canUseInPlace()){chooseFolder(LINK);return;}
        dialog().setTitle(Texts.t(this,"launcher.in_place.access_title"))
            .setMessage(Texts.t(this,"launcher.in_place.access_message"))
            .setNegativeButton(Texts.t(this,"common.cancel"),null)
            .setPositiveButton(Texts.t(this,"launcher.common.open_settings"),(dialog,which)->{
                awaitingAccess=true;
                try{startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,Uri.parse("package:"+getPackageName())));}
                catch(Exception e){startActivity(new Intent(android.provider.Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION));}
            }).show();
    }
    /** Both the original ⋮ and the new launcher's Options open this menu. */
    private void showOptions(View anchor){
        boolean idle=!busy&&!running&&!tools;
        Dialog menu=new Dialog(this);menu.requestWindowFeature(Window.FEATURE_NO_TITLE);
        DisplayPatch.controlDialog(this,menu);
        LinearLayout panel=panel();
        Switch design=new Switch(this);
        design.setText(Texts.upper(this,Texts.t(this,"launcher.menu.new_design")));
        design.setTypeface(Look.mono());design.setLetterSpacing(.12f);design.setTextSize(13);design.setTextColor(look.ink);
        design.setMinHeight(dp(48));design.setPadding(dp(8),0,dp(8),0);design.setSwitchPadding(dp(12));
        design.setShowText(false);
        int[][] states={{android.R.attr.state_checked},{}};
        design.setTrackTintList(new ColorStateList(states,new int[]{look.ok,look.line}));
        design.setThumbTintList(new ColorStateList(states,new int[]{look.onOk,look.mid}));
        design.setChecked(newDesign(this));
        design.setOnCheckedChangeListener((button,enabled)->{
            getSharedPreferences("launcher",MODE_PRIVATE).edit().putBoolean("newDesign",enabled).apply();
            menu.dismiss();
            refresh();
        });
        panel.addView(design,new LinearLayout.LayoutParams(-1,-2));
        TextView hint=look.monoText(Texts.t(this,"launcher.menu.new_design_info"),11,look.mid);
        hint.setPadding(dp(8),0,dp(8),dp(4));panel.addView(hint);
        // Pod Programs has its own panel on the Bunker; this section only appears while there is something to stop or check.
        if(running||busy)section(panel,Texts.t(this,"launcher.main.lunar_tear"));
        if(running||busy)option(panel,menu,1,busy?Texts.t(this,"common.cancel"):Texts.t(this,"launcher.menu.stop"),true);
        if(running)option(panel,menu,10,Texts.t(this,"launcher.menu.check"),true);
        // A computer's server keeps the save, the game data and the server log there: these would act on this device's unused ones.
        if(!remote){
            section(panel,Texts.t(this,"launcher.menu.data"));
            if(!idle){TextView note=look.monoText("> "+Texts.t(this,"launcher.menu.stop_first"),11,look.alert);note.setPadding(0,0,0,dp(4));panel.addView(note);}
            option(panel,menu,2,Texts.t(this,"launcher.menu.import_master"),idle);
            option(panel,menu,3,Texts.t(this,"launcher.menu.export_save"),idle&&new File(FilesStore.data(this),"game.db").isFile());
            option(panel,menu,9,Texts.t(this,"launcher.menu.import_save"),idle);
        }
        section(panel,Texts.t(this,"launcher.menu.support"));
        if(!remote)option(panel,menu,4,Texts.t(this,"launcher.menu.log"),true);
        option(panel,menu,11,Texts.t(this,"launcher.menu.export_log"),true);
        option(panel,menu,15,autoDeploy(this)?Texts.t(this,"launcher.menu.auto_deploy_on"):Texts.t(this,"launcher.menu.auto_deploy_off"),true);
        option(panel,menu,17,Texts.t(this,"launcher.menu.server","server",remote?RemoteServer.host(this):Texts.t(this,"launcher.server.this_device")),!busy);
        option(panel,menu,12,Texts.t(this,"launcher.menu.display","mode",Texts.t(this,"launcher.display."+Look.display(this))),true);
        if(SecondDisplay.any(this))option(panel,menu,16,Texts.t(this,"launcher.menu.second","mode",Texts.t(this,"launcher.second."+SecondDisplay.mode(this))),true);
        option(panel,menu,13,Updater.enabled(this)?Texts.t(this,"launcher.menu.updates_on"):Texts.t(this,"launcher.menu.updates_off"),true);
        option(panel,menu,14,Texts.t(this,"launcher.menu.check_updates"),true);
        option(panel,menu,5,Texts.t(this,"launcher.menu.app_settings"),true);
        option(panel,menu,6,Texts.t(this,"launcher.menu.help"),true);
        option(panel,menu,7,Texts.t(this,"launcher.menu.about"),true);
        // The frame sits on a holder around the list, so it stays put while the list scrolls,
        // and a small margin leaves room for its corner brackets.
        panel.setBackground(null);panel.setPadding(0,0,0,0);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);scroll.setVerticalScrollBarEnabled(false);
        FrameLayout holder=new FrameLayout(this);holder.setBackground(look.floating());
        int pad=look.framePadding()+dp(2);holder.setPadding(pad,pad-dp(6),pad,pad-dp(6));
        holder.addView(scroll);
        FrameLayout margin=new FrameLayout(this);margin.setPadding(dp(4),dp(4),dp(4),dp(4));margin.addView(holder);
        menu.setContentView(margin);
        Window window=menu.getWindow();
        if(window!=null){
            window.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0));
            window.setLayout(Math.min(getResources().getDisplayMetrics().widthPixels-dp(32),dp(420)),-2);
            window.setDimAmount(look.dark?.6f:.35f);
        }
        menu.show();
    }
    private void section(LinearLayout panel,String title){
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,dp(panel.getChildCount()==0?6:16),0,dp(6));panel.addView(look.header(title),p);
    }
    private void option(LinearLayout panel,Dialog menu,int id,String label,boolean enabled){
        // Same voice as the rest of the Bunker: uppercase monospace, like GAME FILES and the Pod Programs tabs.
        TextView item=look.monoText("■  "+Texts.upper(this,label),13,look.ink);item.setLetterSpacing(.12f);item.setGravity(Gravity.CENTER_VERTICAL);item.setMinHeight(dp(44));item.setPadding(dp(8),0,dp(8),0);
        item.setBackground(new RippleDrawable(ColorStateList.valueOf(look.line),null,new android.graphics.drawable.ColorDrawable(0xffffffff)));
        item.setEnabled(enabled);item.setAlpha(enabled?1f:.4f);item.setFocusable(enabled);
        if(enabled)item.setOnClickListener(v->{menu.dismiss();onOption(id);});
        item.setAccessibilityDelegate(new View.AccessibilityDelegate(){@Override public void onInitializeAccessibilityNodeInfo(View host,android.view.accessibility.AccessibilityNodeInfo info){super.onInitializeAccessibilityNodeInfo(host,info);info.setClassName(Button.class.getName());}});
        panel.addView(item,new LinearLayout.LayoutParams(-1,-2));
        View rule=new View(this);rule.setBackgroundColor(look.line);panel.addView(rule,new LinearLayout.LayoutParams(-1,1));
    }
    /** ⋮ Server: a computer's name or address plays on its server (RemoteServer); empty, on this device. */
    private void chooseServer(){
        EditText field=new EditText(this);
        field.setSingleLine(true);
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);
        field.setText(RemoteServer.host(this));
        field.setHint(Texts.t(this,"launcher.server.this_device"));
        field.setTextColor(look.ink);field.setHintTextColor(look.mid);  // the dialog follows Look, the activity's theme does not
        FrameLayout box=new FrameLayout(this);box.setPadding(dp(20),dp(10),dp(20),0);box.addView(field);
        dialog().setTitle(Texts.t(this,"launcher.server.title")).setMessage(Texts.t(this,"launcher.server.info")).setView(box)
            .setNegativeButton(Texts.t(this,"common.cancel"),null)
            .setPositiveButton(Texts.t(this,"common.ok"),(d,w)->{
                if(field.getText().toString().trim().equals(RemoteServer.host(this)))return;
                // Another server is another save: what runs now is stopped, as ⋮ › Stop does.
                if(running||tools){autoAttempted=true;launchWhenReady=false;run(ServerService.STOP,null);}
                RemoteServer.host(this,field.getText().toString());recreate();}).show();
    }
    /** Light, dark, or the phone's own setting. */
    private void chooseDisplay(){
        String[] modes={"system","light","dark"};
        int current=java.util.Arrays.asList(modes).indexOf(Look.display(this));
        dialog().setTitle(Texts.t(this,"launcher.display.title")).setSingleChoiceItems(new String[]{Texts.t(this,"launcher.display.system"),Texts.t(this,"launcher.display.light"),Texts.t(this,"launcher.display.dark")},Math.max(0,current),(d,which)->{
            d.dismiss();
            if(which==current)return;
            Look.display(this,modes[which]);
            recreate();
        }).setNegativeButton(Texts.t(this,"common.cancel"),null).show();
    }
    /** The second display of a two-screen device (SecondDisplay): built-in ones only, any, or none. */
    private void chooseSecond(){
        String[] modes={"auto","on","off"};
        int current=java.util.Arrays.asList(modes).indexOf(SecondDisplay.mode(this));
        dialog().setTitle(Texts.t(this,"launcher.second.title")).setSingleChoiceItems(new String[]{Texts.t(this,"launcher.second.auto"),Texts.t(this,"launcher.second.on"),Texts.t(this,"launcher.second.off")},Math.max(0,current),(d,which)->{
            d.dismiss();
            if(which==current)return;
            SecondDisplay.mode(this,modes[which]);
            // At once: a choice no display fits (Off, or Auto without a built-in one) closes the screen; one that
            // fits opens it beside a game that is running, or leaves it open.
            if(SecondDisplay.find(this)==-1)SecondScreenActivity.close(this);
            else if(SecondScreenActivity.gameAlive(this))SecondScreenActivity.open(this,"map");
            Toast.makeText(this,Texts.t(this,"launcher.second.about"),Toast.LENGTH_LONG).show();
        }).setNegativeButton(Texts.t(this,"common.cancel"),null).show();
    }
    /** Auto deploy (⋮ menu, on by default): opening Bunker starts Lunar Tear and the game; off, it opens on the launcher. */
    static boolean autoDeploy(Context c){return c.getSharedPreferences("launcher",MODE_PRIVATE).getBoolean("autoDeploy",true);}
    static boolean newDesign(Context c){return c.getSharedPreferences("launcher",MODE_PRIVATE).getBoolean("newDesign",true);}
    private void onOption(int id){
        switch(id){
            case 15: {boolean on=!autoDeploy(this);getSharedPreferences("launcher",MODE_PRIVATE).edit().putBoolean("autoDeploy",on).apply();
                if(!on){autoAttempted=true;launchWhenReady=false;}   // off now: nothing starts by itself from here
                Toast.makeText(this,on?Texts.t(this,"launcher.menu.auto_deploy_on_toast"):Texts.t(this,"launcher.menu.auto_deploy_off_toast"),Toast.LENGTH_SHORT).show();break;}
            case 12: chooseDisplay();break;
            case 16: chooseSecond();break;
            case 13: Updater.enabled(this,!Updater.enabled(this));if(Updater.enabled(this))Updater.recheck(this,r->renderUpdate());break;
            case 14: Updater.recheck(this,r->renderUpdate());Toast.makeText(this,Texts.t(this,"launcher.menu.checking_updates"),Toast.LENGTH_SHORT).show();break;
            case 1: autoAttempted=true;launchWhenReady=false;run(ServerService.STOP,null);break;
            case 2: {Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);openPicker(i,MASTER);break;}
            case 3: {Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_TITLE,"lunar-tear-saves-"+new SimpleDateFormat("yyyyMMdd-HHmm",Locale.US).format(new Date())+".zip");openPicker(i,BACKUP);break;}
            case 4: showLog();break;
            case 5: startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+getPackageName())));break;
            case 6: help();break;
            case 7: about();break;
            case 9: confirmSaveImport();break;
            case 10: query(3);break;
            case 11: {Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").addCategory(Intent.CATEGORY_OPENABLE);i.putExtra(Intent.EXTRA_TITLE,"lunar-tear-log-"+new SimpleDateFormat("yyyyMMdd-HHmm",Locale.US).format(new Date())+".zip");openPicker(i,LOGS);break;}
            case 17: chooseServer();break;
            case 8: autoAttempted=true;launchWhenReady=false;startActivity(screen(ToolsActivity.class));break;
        }
    }
    /** About: the version, the credits (licence lines stay as their authors wrote them) and the disclaimer. */
    private void about(){
        String text=String.join("\n",Texts.t(this,"launcher.about.version","version",BuildConfig.BUNKER_VERSION),Texts.t(this,"launcher.about.tagline"),Texts.t(this,"launcher.about.created","author","veritr1x","site","github.com/veritr1x/bunker"))
            +"\n\n"+Texts.upper(this,Texts.t(this,"launcher.about.credits"))+"\n"+String.join("\n",Texts.t(this,"launcher.about.credit_lunar_tear"),"MIT License · Copyright 2026 Ilya Groshev.",Texts.t(this,"launcher.about.credit_lunar_scripts"),Texts.t(this,"launcher.about.credit_lunar_base"),Texts.t(this,"launcher.about.credit_patcher"),Texts.t(this,"launcher.about.credit_threejs"),Texts.t(this,"launcher.about.credit_chaquopy"),Texts.t(this,"launcher.about.credit_upscaling"))
            +"\n\n"+Texts.t(this,"launcher.about.disclaimer");
        dialog().setTitle("Bunker").setMessage(text).setNeutralButton(Texts.t(this,"launcher.about.open_github"),(d,w)->startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse("https://github.com/veritr1x/bunker")))).setPositiveButton(Texts.t(this,"common.close"),null).show();
    }
    private void confirmSaveImport(){
        dialog().setTitle(Texts.t(this,"launcher.save_import.title"))
            .setMessage(Texts.t(this,"launcher.save_import.message"))
            .setNegativeButton(Texts.t(this,"common.cancel"),null)
            .setPositiveButton(Texts.t(this,"launcher.save_import.choose"),(dialog,which)->{Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);openPicker(i,SAVE);})
            .show();
    }
    private void run(String action,Uri uri){
        Intent intent=new Intent(this,ServerService.class).setAction(action);if(uri!=null)intent.setData(uri);
        // Stopping never puts the service in the foreground, so it must not be started as a foreground service.
        if(ServerService.STOP.equals(action)||ServerService.CLOSE_TOOLS.equals(action))startService(intent);else startForegroundService(intent);
    }
    /**
     * Starts the game, first building the Archive's index when it is missing or
     * out of date (new game files, or an update that indexes more), so the
     * Archive and the pages that name things from it are ready in the game.
     */
    private void launchAfterIndex(){
        if(remote){openGame();return;}  // the Archive's index is the computer's
        if(indexChecked||indexing){if(!indexing)openGame();return;}
        checkIndex(true);
    }
    /** Checks the Archive's index, building it when missing or out of date; with thenOpen, starts the game afterwards. */
    private void checkIndex(boolean thenOpen){
        indexing=true;openedWhileIndexing=false;indexText=Said.text("launcher.index.checking");indexDetail="";archiveLine.setText(indexShown());
        final File assets=FilesStore.root(this),data=new File(getFilesDir(),"archive");
        new Thread(()->{
            String done=Said.text("launcher.index.ready"),detail="";
            try{
                if(!Python.isStarted())Python.start(new AndroidPlatform(getApplicationContext()));
                com.chaquo.python.PyObject archive=Python.getInstance().getModule("android_archive");
                JSONObject st=new JSONObject(archive.callAttr("build_index",assets.getAbsolutePath(),data.getAbsolutePath()).toString());
                while(st.optBoolean("running")){
                    int total=st.optInt("total"),pct=total>0?Math.min(99,st.optInt("done")*100/total):0;
                    indexText=Said.text("launcher.index.indexing","percent",Texts.number(this,pct));
                    indexDetail=st.optString("step");
                    Thread.sleep(500);
                    st=new JSONObject(archive.callAttr("index_status",assets.getAbsolutePath(),data.getAbsolutePath()).toString());
                }
                if(!st.optBoolean("possible"))done=Said.text("launcher.index.no_game_text");
                else if(!st.optBoolean("ready")){done=Said.text("launcher.index.not_built");detail=st.optString("error");}
            }catch(Exception|LinkageError error){
                android.util.Log.e("LunarTear","Archive index failed",error);
                done=Said.text("launcher.index.not_built");
            }
            final String result=done,resultDetail=detail;
            runOnUiThread(()->{
                indexing=false;indexChecked=true;indexText=result;indexDetail=resultDetail;archiveLine.setText(indexShown());
                if(thenOpen&&foreground&&running&&!tools&&!openedWhileIndexing)openGame();
            });
        },"archive-index-check").start();
    }
    @Override protected void controllerToggle() {
        if (getIntent().getBooleanExtra("fromGame", false) && running && !busy && !tools) openGame(true);
    }
    /** Opened from the second screen's Bunker tab (SecondScreenActivity): this launcher is on the lower display. */
    private boolean fromSecond(){return getIntent().getBooleanExtra(SecondScreenActivity.FROM,false);}
    /** Pod Programs or the Archive, told where it was opened from: over the second screen they only close. */
    private Intent screen(Class<?> screen){return new Intent(this,screen).putExtra(SecondScreenActivity.FROM,fromSecond());}
    private void openGame(){ openGame(false); }
    /** Deploy while playing on a computer: its settings again (changed there since), then the game; a failed sync still plays. */
    private void syncThenOpen(){
        new Thread(()->{
            String error=NativeBridge.sync(ToolsRuntime.directory(this).getAbsolutePath(),FilesStore.data(this).getAbsolutePath(),FilesStore.root(this).getAbsolutePath());
            if(error==null||!error.isEmpty())android.util.Log.w("LunarTear","Settings from "+RemoteServer.host(this)+" not synced: "+error);
            runOnUiThread(this::openGame);
        },"sync").start();
    }
    private void openGame(boolean resume){
        if(!resume && remote && RemoteServer.host(this).contains("~")
                && !new File(FilesStore.data(this),"remote-player.ready").isFile()){
            onOption(8);
            return;
        }
        if(indexing)openedWhileIndexing=true;
        Intent intent=null;
        try {
            android.content.pm.ApplicationInfo info=getPackageManager().getApplicationInfo(getPackageName(),PackageManager.GET_META_DATA);
            String game=info.metaData==null?null:info.metaData.getString("org.veritr1x.bunker.GAME_ACTIVITY");
            if(game!=null) intent=new Intent().setClassName(this,game);
            else {
                intent=getPackageManager().getLaunchIntentForPackage("com.square_enix.android_googleplay.nierspww");
                if(intent==null)intent=getPackageManager().getLaunchIntentForPackage("com.square_enix.android_googleplay.nierspjp");
            }
        } catch(PackageManager.NameNotFoundException ignored){}
        if(intent==null)dialog().setTitle(Texts.t(this,"launcher.install_game.title")).setMessage(Texts.t(this,"launcher.install_game.message")).setPositiveButton(Texts.t(this,"common.ok"),null).show();
        else {
            if (resume || fromSecond()) intent.addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
            // From the lower display: the game's own task on its own display, not a game started in this one.
            if (fromSecond()) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            String unity=DisplayPatch.unityArguments(this);
            if(unity!=null)intent.putExtra("unity",unity);
            // From the lower display the game goes to the device's own; from the launcher above it opens
            // where the launcher is, as it always did.
            if (fromSecond()) {
                android.app.ActivityOptions options=android.app.ActivityOptions.makeBasic();
                options.setLaunchDisplayId(Display.DEFAULT_DISPLAY);
                startActivity(intent,options.toBundle());
            }
            else startActivity(intent);
            SecondScreenActivity.openWithGame(this);
            if (fromSecond()) finish();
        }
    }
    private void openUrl(String url){
        try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(url)));}catch(ActivityNotFoundException ignored){}
    }
    /** Draws the update panel from Updater's state: the release, and the update's progress or failure. */
    private void renderUpdate(){
        Updater.Release r=Updater.current;
        if(!Updater.shown(this,r)){
            updatePanel.setVisibility(View.GONE);
            // After Later the overview keeps its Update icon, which brings the offer back (update-show).
            JSONObject waiting=null;
            try{if(r!=null&&!r.version.equals(Updater.skipped(this)))waiting=new JSONObject().put("available",true);}catch(org.json.JSONException ignored){}
            if(home!=null)home.update(waiting);
            return;
        }
        // The overview shows the offer in its own banner; the classic page keeps this panel.
        updatePanel.setVisibility(home!=null&&home.visible()?View.GONE:View.VISIBLE);
        boolean running=Updater.updating(),canUpdate=r.offer==Updater.Offer.UPDATE;
        String text=Texts.t(this,"launcher.main.update_available","version",r.version);
        if(r.offer==Updater.Offer.WEB_BUILDER)text+="\n> "+Texts.t(this,"launcher.main.update_needs_web");
        else if(r.offer==Updater.Offer.OWN_KEY)text+="\n> "+Texts.t(this,"launcher.main.update_own_key");
        if(running&&!Updater.status.isEmpty())text=Texts.said(this,Updater.status);
        else if(Updater.statusFailed)text+="\n> "+Texts.said(this,Updater.status);
        updateText.setText(text);
        updateText.setTextColor(Updater.statusFailed&&!running?look.alert:look.ink);
        updateButton.setText(running?Texts.upper(this,Texts.t(this,"common.cancel")):Texts.upper(this,Texts.t(this,"launcher.main.update")));
        // Cancel only while downloading: the build and the installer then finish on their own.
        updateButton.setVisibility(canUpdate&&(!running||Updater.cancellable())?View.VISIBLE:View.GONE);
        updateWeb.setVisibility(!running&&(!canUpdate||Updater.statusFailed)?View.VISIBLE:View.GONE);
        for(Button b:new Button[]{updateLater,updateSkip})b.setVisibility(running?View.GONE:View.VISIBLE);
        if(home!=null)home.update(homeUpdate(r,running));
    }
    /** The update panel's offer as the overview banner's text: {title, detail, progress, working, actions}. */
    private JSONObject homeUpdate(Updater.Release r,boolean running){
        try{
            JSONObject u=new JSONObject(),actions=new JSONObject();
            String detail="";
            if(r.offer==Updater.Offer.WEB_BUILDER)detail=Texts.t(this,"launcher.main.update_needs_web");
            else if(r.offer==Updater.Offer.OWN_KEY)detail=Texts.t(this,"launcher.main.update_own_key");
            if(running){
                String now=Updater.status.isEmpty()?Texts.t(this,"launcher.main.update_available","version",r.version):Texts.said(this,Updater.status);
                u.put("title",now).put("working",true);
                java.util.regex.Matcher percent=java.util.regex.Pattern.compile("(\\d+)%").matcher(now);
                if(percent.find())u.put("progress",Integer.parseInt(percent.group(1)));
                if(updateButton.getVisibility()==View.VISIBLE)actions.put("cancel",Texts.t(this,"common.cancel"));
            }else{
                u.put("available",true).put("title",Texts.t(this,"launcher.main.update_available","version",r.version));
                if(Updater.statusFailed)detail=(detail.isEmpty()?"":detail+"\n")+Texts.said(this,Updater.status);
                if(updateButton.getVisibility()==View.VISIBLE)actions.put("install",Texts.t(this,"launcher.main.update"));
                if(updateWeb.getVisibility()==View.VISIBLE)actions.put("builder",Texts.t(this,"launcher.main.web_builder"));
                actions.put("notes",Texts.t(this,"launcher.main.whats_new")).put("later",Texts.t(this,"launcher.main.later")).put("skip",Texts.t(this,"launcher.main.skip"));
            }
            if(!detail.isEmpty())u.put("detail",detail);
            return u.put("actions",actions);
        }catch(org.json.JSONException e){return null;}
    }
    /** A button of the overview's update banner: the same as the panel's own. */
    private void updateFromHome(String name){
        Updater.Release r=Updater.current;
        if("show".equals(name)){
            if(r!=null&&Updater.later&&!Updater.updating()&&home.visible()){Updater.later=false;renderUpdate();}
            return;
        }
        if(r==null||!Updater.shown(this,r)||!home.visible())return;
        boolean running=Updater.updating();
        switch(name){
            case "install": if(!running&&updateButton.getVisibility()==View.VISIBLE)updateButton.performClick(); break;
            case "cancel": if(running&&updateButton.getVisibility()==View.VISIBLE)updateButton.performClick(); break;
            case "builder": if(updateWeb.getVisibility()==View.VISIBLE)updateWeb.performClick(); break;
            case "notes": openUrl(r.notes); break;
            case "later": if(!running)updateLater.performClick(); break;
            case "skip": if(!running)updateSkip.performClick(); break;
        }
    }
    private void startUpdate(){
        if(Updater.current==null)return;
        if(!getPackageManager().canRequestPackageInstalls()){
            dialog().setTitle(Texts.t(this,"launcher.allow_updates.title")).setMessage(Texts.t(this,"launcher.allow_updates.message"))
                .setPositiveButton(Texts.t(this,"launcher.common.open_settings"),(d,w)->startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+getPackageName()))))
                .setNegativeButton(Texts.t(this,"common.cancel"),null).show();
            return;
        }
        Updater.status="";Updater.statusFailed=false;
        Context app=getApplicationContext();
        if(Updater.apply(this,Updater.current,()->{
            for(String action:new String[]{ServerService.CLOSE_TOOLS,ServerService.STOP})app.startService(new Intent(app,ServerService.class).setAction(action));
        }))renderUpdate();
    }
    private void updateFailed(String message){
        Updater.status=message;Updater.statusFailed=true;renderUpdate();
    }
    private void help(){
        dialog().setTitle(Texts.t(this,"launcher.menu.help")).setMessage(String.join("\n\n",Texts.t(this,"launcher.help.server"),Texts.t(this,"launcher.help.notification"),Texts.t(this,"launcher.help.samsung")))
            .setPositiveButton(Texts.t(this,"common.close"),null).show();
    }
    /** The "i" beside Pod Programs, on either layout. */
    private TextView podsInfo(){return look.info(Texts.t(this,"launcher.main.pod_programs"),Texts.t(this,"launcher.main.pod_programs_info"));}
    private void showLog(){query(2);}
    /** Shows whether the game can reach this server on each of its ports. */
    private void showServerCheck(String report){
        StringBuilder text=new StringBuilder();
        boolean ok=false;
        try{
            org.json.JSONObject r=new org.json.JSONObject(report);ok=r.optBoolean("ok");
            org.json.JSONArray checks=r.getJSONArray("checks");
            for(int i=0;i<checks.length();i++){
                org.json.JSONObject c=checks.getJSONObject(i);
                text.append(c.optBoolean("ok")?"✓ ":"✗ ").append(Texts.t(this,"launcher.check.port","name",c.optString("name"),"port",c.optInt("port")));
                if(!c.optBoolean("ok"))text.append("\n   ").append(c.optString("detail"));
                text.append("\n");
            }
        }catch(Exception e){text.append(Texts.t(this,"launcher.check.not_running"));}
        dialog().setTitle(ok?Texts.t(this,"launcher.check.ok"):Texts.t(this,"launcher.check.failed")).setMessage(text.toString().trim()).setPositiveButton(Texts.t(this,"common.close"),null).show();
    }
    private void displayLog(String nativeStatus){
        String value;
        try{JSONObject s=new JSONObject(nativeStatus);value=s.optString("logs","");if(value.isEmpty())value=Texts.t(this,"launcher.log.empty");}
        catch(Throwable e){value=Texts.t(this,"launcher.log.unavailable","error",String.valueOf(e.getMessage()));}
        TextView t=look.monoText(value,12,look.ink);t.setTextIsSelectable(true);t.setPadding(dp(18),dp(12),dp(18),dp(12));ScrollView sc=new ScrollView(this);sc.addView(t);
        dialog().setTitle(Texts.t(this,"launcher.menu.log")).setView(sc).setPositiveButton(Texts.t(this,"common.close"),null).show();
    }
    private void exportLogs(Uri uri){
        String version;try{version=getPackageManager().getPackageInfo(getPackageName(),0).versionName;}catch(Exception e){version="unknown";}
        String info="Bunker "+BuildConfig.BUNKER_VERSION+", package "+getPackageName()+" "+version+"\nAndroid "+Build.VERSION.RELEASE+" (API "+Build.VERSION.SDK_INT+")\nDevice "+Build.MANUFACTURER+" "+Build.MODEL+"\nPort offset "+Ports.offset(this);
        new Thread(()->{
            String error;
            try(ParcelFileDescriptor fd=getContentResolver().openFileDescriptor(uri,"rwt")){
                error=fd==null?Texts.t(this,"launcher.log.cant_open"):NativeBridge.exportAppLogs(
                    FilesStore.logs(this).getAbsolutePath(),getFilesDir().getAbsolutePath(),
                    ToolsRuntime.directory(this).getAbsolutePath(),fd.getFd(),info);
            }catch(Exception e){error=e.getMessage();}
            String result=error;
            runOnUiThread(()->dialog().setTitle(result==null||result.isEmpty()?Texts.t(this,"launcher.log.exported"):Texts.t(this,"launcher.log.export_failed"))
                .setMessage(result==null||result.isEmpty()?Texts.t(this,"launcher.log.exported_info"):result).setPositiveButton(Texts.t(this,"common.close"),null).show());
        },"export-logs").start();
    }
    @Override protected void onActivityResult(int code,int result,Intent data){
        pickingFile=false;
        super.onActivityResult(code,result,data);if(result!=RESULT_OK||data==null||data.getData()==null)return;
        Uri uri=data.getData();
        if(code==LOGS){exportLogs(uri);return;}
        if(code==ASSETS||code==MASTER||code==LINK){try{getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);}catch(SecurityException ignored){}}
        if(code==ASSETS)run(ServerService.ASSETS,uri);else if(code==MASTER)run(ServerService.MASTER,uri);else if(code==BACKUP)run(ServerService.BACKUP,uri);else if(code==SAVE)run(ServerService.SAVE,uri);else if(code==ARCHIVE)run(ServerService.ARCHIVE,uri);else if(code==LINK)run(ServerService.LINK,uri);
    }
}
