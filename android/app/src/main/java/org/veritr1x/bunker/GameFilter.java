package org.veritr1x.bunker;

import static org.veritr1x.bunker.FilterFrame.*;
import static org.veritr1x.bunker.FilterFrame.Shape.*;
import static org.veritr1x.bunker.GameFilterOptions.*;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.view.accessibility.AccessibilityNodeInfo;
import android.app.Dialog;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.Locale;
import java.util.TreeSet;
import java.util.function.BooleanSupplier;

// Attached to the Unity game window. No overlay permission, server filtering,
// persisted selection or synthetic taps. Only the list currently on screen
// can answer a search request or accept the result.
final class GameFilter {
    // Page kinds sent by in_game_filter.h, independent of Summons' own tabs.
    private static final int SUMMON_PAGE=1, QUEST_PAGE=2, SHOP_PAGE=3, EXCHANGE_PAGE=4;
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static volatile WeakReference<GameFilter> current = new WeakReference<>(null);
    private final Activity game;
    private final TextView open;
    private volatile int generation;
    private volatile long ping;
    private volatile int kind;
    private volatile boolean covered;
    private volatile int skills;
    private GameFilterOptions applied = new GameFilterOptions();
    private volatile int[] indices;
    private Runnable reorderSummons;
    private int pending, requestedGeneration;
    private volatile Dialog dialog;
    private JSONObject names;

    static void attach(Activity game) {
        if (game == null || game.isFinishing()) return;
        GameFilter previous = current.get();
        if (previous != null && previous.game == game && previous.open.getParent() != null) return;
        GameFilter filter = new GameFilter(game);
        current = new WeakReference<>(filter);
    }

    private float scale() {
        android.util.DisplayMetrics metrics = game.getResources().getDisplayMetrics();
        return Math.min(metrics.heightPixels / 540f, metrics.widthPixels / 960f);
    }

    private int unit(float value) { return Math.round(value * scale()); }

    private TextView label(String text, int color, int size) {
        return label(new TextView(game),text,color,size);
    }

    private TextView label(TextView v, String text, int color, int size) {
        v.setText(text);
        v.setTextColor(color);
        v.setGravity(Gravity.CENTER_VERTICAL);
        v.setMaxLines(1);
        v.setHorizontallyScrolling(false);
        v.setEllipsize(TextUtils.TruncateAt.END);
        v.setIncludeFontPadding(false);
        v.setLetterSpacing(.02f);
        v.setTextSize(TypedValue.COMPLEX_UNIT_PX, unit(size));
        return v;
    }

    private TextView button(String text, FilterFrame.Shape shape, int size) {
        TextView v = label(new TextView(game) {
            @Override public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
                super.onInitializeAccessibilityNodeInfo(info);
                if (shape == CHECK || shape == HEADER || shape == RADIO) {
                    info.setClassName(shape == RADIO ? "android.widget.RadioButton" : "android.widget.CheckBox");
                    info.setCheckable(true);
                    info.setChecked(isSelected());
                } else info.setClassName("android.widget.Button");
            }
        },text,shape == BUTTON ? PAPER : SAND,size);
        FilterTouch.attach(v,scale());
        v.setGravity(Gravity.CENTER);
        v.setPadding(unit(7),0,unit(7),0);
        v.setBackground(new FilterFrame(scale(),shape));
        v.setAutoSizeTextTypeUniformWithConfiguration(unit(10),unit(size),1,TypedValue.COMPLEX_UNIT_PX);
        return v;
    }

    private GameFilter(Activity activity) {
        game = activity;
        open = button(Texts.t(game,"ingame.filter.open"), BUTTON, 16);
        open.setVisibility(View.GONE);
        open.setOnClickListener(v -> request(-1));
        addButton();
    }

    private void addButton() {
        game.addContentView(open,new FrameLayout.LayoutParams(unit(84),unit(28),Gravity.TOP|Gravity.RIGHT));
    }

    // Called by Unity to request the catalog (-1) or apply matching indices (-2).
    // Covered: a game message or a summon's movie is passing where the button sits, and this view
    // would otherwise stay on top of it.
    // Skills: the game's Skills button shows on this summon, in the Filter's place,
    // and where the Filter stands instead: see place().
    static int poll(int kind, int generation, boolean covered, int skills) {
        GameFilter f = current.get();
        if (f == null) return 0;
        f.ping = SystemClock.uptimeMillis();
        if (covered != f.covered) {
            f.covered = covered;
            main.post(f::uncover);
        }
        if (skills != f.skills) {
            f.skills = skills;
            main.post(f::place);
        }
        if (generation != f.generation || kind != f.kind) {
            main.post(() -> {
                // Several Unity frames can arrive before Android finishes laying out
                // the dialog. A second request for this page must leave it open.
                if (generation != f.generation || kind != f.kind) f.show(kind,generation);
            });
            return 0;
        }
        synchronized (f) {
            int value = f.pending;
            f.pending = 0;
            return f.requestedGeneration == generation ? value : 0;
        }
    }

    private synchronized void request(int value) {
        requestedGeneration = generation;
        pending = value;
    }

    private final Runnable hide = new Runnable() {
        public void run() {
            if (kind == 0 || game.isDestroyed()) return;
            if (dialog != null || SystemClock.uptimeMillis()-ping < 850) main.postDelayed(this,450);
            else show(0,generation);
        }
    };

    // Leaves an open Filter dialog and the current choices alone. GONE, not
    // INVISIBLE: only a new layout makes Unity's SurfaceView show the button again.
    private void uncover() {
        if (kind != 0) open.setVisibility(covered ? View.GONE : View.VISIBLE);
    }

    // Keep Exchange clear of all three medal counters, just left of To Event
    // in the footer. Summons sits between Collection and Rates,
    // where the game shows its Skills button on some summons: there the Filter
    // stands under Collection (1) or under Rates (3), whichever Mama's words do not
    // hang from, or in Collection's place where Collection is hidden (2).
    private void place() {
        if (kind == 0 || open.getParent() == null) return;
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams)open.getLayoutParams();
        boolean summons = kind == SUMMON_PAGE;
        params.width = unit(summons ? 84 : 56);
        params.height = unit(summons ? 28 : 29);
        if (kind == EXCHANGE_PAGE) {
            params.gravity = Gravity.BOTTOM | Gravity.RIGHT;
            params.setMargins(0,0,unit(134),unit(72.5f));
        } else if (summons) {
            params.gravity = Gravity.TOP | Gravity.RIGHT;
            params.setMargins(0,unit(skills == 1 || skills == 3 ? 116 : 74),
                    unit(skills == 0 ? 111 : skills == 3 ? 26 : 229),0);
        } else {
            params.gravity = Gravity.TOP | Gravity.LEFT;
            params.setMargins(unit(kind==QUEST_PAGE ? 224 : 296),unit(16),0,0);
        }
        open.setLayoutParams(params);
    }

    private void show(int page, int token) {
        if (game.isDestroyed() || game.isFinishing()) return;
        if (open.getParent() == null) addButton();
        main.removeCallbacks(hide);
        if (dialog != null) dialog.dismiss();
        request(0);
        if (token != generation) {
            applied = new GameFilterOptions();
            indices = null;
            reorderSummons = null;
        }
        kind = page;
        generation = token;
        boolean entering = open.getVisibility() != View.VISIBLE;
        open.setVisibility(page == 0 || covered ? View.GONE : View.VISIBLE);
        if (page == 0) return;
        open.setAutoSizeTextTypeUniformWithConfiguration(unit(10),unit(page==SUMMON_PAGE?16:13),1,TypedValue.COMPLEX_UNIT_PX);
        open.setBackground(new FilterFrame(scale(),BUTTON));
        open.setSelected(applied.active());
        open.bringToFront();
        place();
        if (entering) {
            // Unity's SurfaceView reserves the button bounds at layout time.
            // Keep the outer rim inside this rectangle for the entire fade.
            open.setAlpha(.05f);
            open.animate().alpha(1).setDuration(160).start();
        }
        main.postDelayed(hide,900);
    }

    static void results(int kind, int token, int label, String[] rows, int[] ids, int[] types) {
        main.post(() -> {
            GameFilter f = current.get();
            if (f != null && f.generation == token && kind == f.kind && f.dialog == null
                    && !f.game.isFinishing() && !f.game.isDestroyed()) {
                Options options=f.new Options(label&255,rows,ids,types,(label&512)!=0);
                if ((label&256)!=0) options.restore();
                else options.show();
            }
        });
    }

    private JSONObject titles() {
        if (names == null) names = readTitles(game);
        return names;
    }

    static JSONObject readTitles(Context context) {
        try (InputStream input = context.getAssets().open("lunar/summon-search.json")) {
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            for (int n; (n=input.read(buffer))>0;) data.write(buffer,0,n);
            return new JSONObject(data.toString(StandardCharsets.UTF_8.name()));
        } catch (Exception ignored) { return new JSONObject(); }
    }

    // Java submits original indices only. Unity checks the tab, generation,
    // bounds and uniqueness before changing any visible rows.
    static int[] selection(int token) {
        GameFilter f = current.get();
        return f != null && f.generation == token ? f.indices : null;
    }

    private SharedPreferences preferences(int tab) {
        return game.getSharedPreferences("game-filter-"+tab,Context.MODE_PRIVATE);
    }

    private static void loadOptions(SharedPreferences prefs, GameFilterOptions draft, boolean live, boolean calendar) {
        draft.character=prefs.getString("character","");
        draft.series=prefs.getString("series","");
        draft.query=prefs.getString("query","");
        draft.weapons=prefs.getInt("weapons",0);
        draft.selected=prefs.getInt("selected",0);
        draft.extra=live ? prefs.getInt("extra",0) : 0;
        draft.year=prefs.getInt("year",0);
        draft.month=prefs.getInt("month",0);
        draft.thisRun=prefs.getBoolean("thisRun",false);
        draft.pinned=prefs.getBoolean("pinned",false);
        draft.soon=calendar && prefs.getBoolean("soon",false);
        draft.sort=prefs.getInt("sort",GAME_ORDER);
        draft.descending=prefs.getBoolean("descending",false);
        if (!calendar && draft.sort==END_ORDER) {draft.sort=GAME_ORDER; draft.descending=false;}
    }

    // Called by Unity when Exchange opens before a source screen. Reuse
    // the existing preferences, including choices made on older versions.
    static String sourceFilter(int tab) {
        GameFilter f=current.get();
        if (f==null || (tab!=SUBQUEST && tab!=PREMIUM)) return null;
        SharedPreferences prefs=f.preferences(tab);
        GameFilterOptions saved=new GameFilterOptions();
        loadOptions(prefs,saved,true,true);
        if (!saved.active()) return null;
        return saved.sourceSettings(prefs.getStringSet("pins",java.util.Collections.emptySet()));
    }

    // Keep just the catalog for this generation. Retaining Options would
    // also keep the filter dialog, its views and the portrait cache alive.
    private void rememberSummons(Options rows) {
        int tab=rows.tabType;
        String[] keys=rows.keys, names=rows.names, search=rows.search;
        int[] tags=rows.tags, months=rows.months;
        long[] dates=rows.dates;
        Costume[][] lineups=rows.lineups;
        Detail[] details=rows.details;
        reorderSummons=() -> {
            SharedPreferences prefs=preferences(tab);
            var pins=prefs.getStringSet("pins",java.util.Collections.emptySet());
            boolean[] favorites=new boolean[keys.length];
            for (int i=0;i<keys.length;i++) favorites[i]=pins.contains(keys[i]);
            int[] visible=applied.filter(tab,names,search,tags,lineups,dates,details,favorites,months);
            if (visible.length==0 && applied.pinned) {
                applied.pinned=false;
                prefs.edit().putBoolean("pinned",false).apply();
                visible=applied.filter(tab,names,search,tags,lineups,dates,details,favorites,months);
            }
            if (visible.length>0) submit(applied,visible,!pins.isEmpty());
        };
    }

    // Unity owns the heart. Apply the same ordering as Filter → Results.
    static int favorite(int token, int tab, int id, boolean toggle) {
        GameFilter f=current.get();
        if (f==null || f.generation!=token || f.kind!=SUMMON_PAGE || f.dialog!=null || f.covered
                || tab<PREMIUM || tab>CHAPTER || id<=0) return -1;
        SharedPreferences prefs=f.preferences(tab);
        String key=String.valueOf(id);
        var saved=prefs.getStringSet("pins",java.util.Collections.emptySet());
        boolean on=saved.contains(key);
        if (toggle) {
            HashSet<String> pins=new HashSet<>(saved);
            if (on) pins.remove(key); else pins.add(key);
            prefs.edit().putStringSet("pins",pins).apply();
            main.post(() -> {
                if (f.generation==token && f.kind==SUMMON_PAGE && f.dialog==null && f.reorderSummons!=null)
                    f.reorderSummons.run();
            });
            on=!on;
        }
        return on ? 1 : 0;
    }

    private void submit(GameFilterOptions changes, int[] visible, boolean reorderedOrFiltered) {
        applied = changes;
        indices = changes.active() || reorderedOrFiltered ? visible : new int[0];
        open.setSelected(indices.length>0);
        request(-2);
    }

    // Local catalog data wins over the packaged cross-region fallback.
    // Read once per dialog so switching calendars can update featured sets.
    private JSONObject filterIndex(String name) {
        File file = new File(FilesStore.data(game),name);
        try {
            if (file.isFile() && file.length() <= 1024*1024)
                return new JSONObject(new String(Files.readAllBytes(file.toPath()),StandardCharsets.UTF_8));
        } catch (Exception ignored) { /* paired play or no local catalog */ }
        return new JSONObject();
    }

    private final class Options {
        final GameFilterOptions draft = new GameFilterOptions(applied);
        final int tabType;
        final String[] names, search;
        final String[] chapterNames = new String[12];
        final int[] tags;
        final long[] dates, runDates, firstDates;
        final String[] titles, keys, release;
        final int[] months;
        final boolean[] favorites;
        final Detail[] details;
        final SharedPreferences prefs;
        final HashSet<String> pins;
        boolean live, calendar;
        int offset;
        boolean hasDates;
        final Costume[][] lineups;
        final TreeSet<String> characters = new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        final TreeSet<String> series = new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        final ScrollView scroll = new ScrollView(game) {
            final android.graphics.Paint bar = new android.graphics.Paint();
            @Override public void onDrawForeground(android.graphics.Canvas canvas) {
                super.onDrawForeground(canvas);
                // BlueStacks runs API 28, before Android supports custom scrollbar drawables.
                int range=computeVerticalScrollRange(), h=getHeight(), w=getWidth();
                if (range<=h) return;
                int size=Math.max(unit(20),h*h/range);
                int top=getScrollY()+(h-size)*getScrollY()/(range-h);
                bar.setColor(0xff211e19);
                canvas.drawRect(w-unit(3),getScrollY(),w,getScrollY()+h,bar);
                bar.setColor(SAND);
                canvas.drawRect(w-unit(3),top,w,top+size,bar);
            }
        };
        static final int OFFERS=0, COSTUMES=1, ORDER=2, HERO=3, SERIES=4, MORE=5, RESULTS=6;
        int page = -1;
        final ArrayList<TextView> tabs = new ArrayList<>();
        final HashMap<String,Bitmap> portraits = new HashMap<>();
        final LinearLayout content = new LinearLayout(game);
        final Dialog box = new Dialog(game,android.R.style.Theme_Material_Dialog_NoActionBar);
        boolean closing;
        final LinearLayout body = new LinearLayout(game);
        final ArrayList<Runnable> controls = new ArrayList<>();
        final TextView count = label("", SAND, 14);
        final TextView apply = button(Texts.t(game,"ingame.filter.apply"), CLOSE, 19);
        final EditText query = new EditText(game);
        int[] matches;
        int available;

        Options(int label, String[] rows, int[] ids, int[] types, boolean snapshot) {
            tabType = switch (kind) {
                case QUEST_PAGE -> SUBQUEST;
                case SHOP_PAGE -> SHOP;
                case EXCHANGE_PAGE -> EXCHANGE;
                default -> label == CHAPTER || label == EVENT_SUMMON ? label : PREMIUM;
            };
            boolean summons = kind == SUMMON_PAGE;
            prefs=preferences(tabType);
            pins=new HashSet<>(prefs.getStringSet("pins",java.util.Collections.emptySet()));
            titles=new String[rows.length];
            keys=new String[rows.length];
            release=new String[rows.length];
            favorites=new boolean[rows.length];
            details=new Detail[rows.length];
            months=new int[rows.length];
            if (snapshot) readDetails();
            names = new String[rows.length];
            search = new String[rows.length];
            tags = new int[rows.length];
            dates = new long[rows.length];
            runDates = new long[rows.length];
            firstDates = new long[rows.length];
            lineups = new Costume[rows.length][];
            JSONObject traits = tabType==PREMIUM ? titles().optJSONObject("_traits") : null;
            JSONObject featured = tabType==PREMIUM ? filterIndex("summon-filter.json") : null;
            JSONObject starts = filterIndex("filter-dates.json");
            String datePrefix = summons ? "s" : tabType==SUBQUEST ? "q" : "shop";
            for (int i=0; i<rows.length; i++) {
                String key = rows[i] == null ? "" : rows[i].replaceAll("<[^>]+>","").trim();
                // Mama's Choice reuses the same artwork for two different tickets.
                String titleKey = key.equals("confirm_weapon") ? key + "#" + ids[i] : key;
                JSONArray info = summons ? titles().optJSONArray(titleKey) : null;
                String name = info != null ? info.optString(0) : key.replace('_',' ');
                names[i] = name.toLowerCase(Locale.ROOT);
                titles[i]=name.replace('\n',' ').replace('\r',' ');
                keys[i]=ids[i]>0 ? String.valueOf(ids[i]) : key;
                favorites[i]=pins.contains(keys[i]);
                release[i]="—";
                if (ids[i]>0) {
                    String id=datePrefix+ids[i];
                    runDates[i]=starts.optLong(id,0);
                    firstDates[i]=starts.optLong("first."+id,0);
                    hasDates |= runDates[i]>0;
                    if (firstDates[i]>0 && firstDates[i]<runDates[i])
                        titles[i]=Texts.t(game,"ingame.filter.rerun")+" · "+titles[i];
                }
                String extra = info != null ? info.optString(1) : "";
                tags[i] = switch (tabType) {
                    case CHAPTER -> chapterTags(key);
                    case EVENT_SUMMON -> eventTags(key,names[i]);
                    case SUBQUEST -> questTags(types[i],ids[i],names[i]);
                    case SHOP, EXCHANGE -> types[i];
                    default -> summonTags(key,names[i],types[i]);
                };
                if (tabType==CHAPTER && (tags[i] & CHAPTER_NUMBERS)!=0) {
                    int number=Integer.numberOfTrailingZeros(tags[i] & CHAPTER_NUMBERS)-4;
                    String chapter=name.split(":",2)[0];
                    String prior=chapterNames[number-1];
                    // In a combined list the same number can have multiple names.
                    chapterNames[number-1]=prior == null || prior.equals(chapter) ? chapter : "";
                    extra += " "+Texts.t(game,"ingame.filter.chapter")+" "+number+" "+storyName(tags[i] & STORY);
                }
                available |= tags[i];
                if (traits != null) {
                    JSONArray list = "bunker_all".equals(key) ? null : featured.optJSONArray(ids[i]+":"+key);
                    if (list == null && info != null) list = info.optJSONArray(2);
                    if (list != null && list.length()>0) {
                        ArrayList<Costume> lineup = new ArrayList<>();
                        for (int pos=0; pos<list.length(); pos++) {
                            JSONArray a = traits.optJSONArray(list.optString(pos));
                            if (a == null || a.length()<4) continue;
                            Costume c = new Costume(a.optString(0),a.optString(1),a.optInt(3));
                            characters.add(c.character);
                            series.add(c.series);
                            lineup.add(c);
                        }
                        lineups[i] = lineup.toArray(new Costume[0]);
                    }
                }
                search[i] = (name+" "+key+" #"+ids[i]+" "+extra).toLowerCase(Locale.ROOT);
            }
            body.setOrientation(LinearLayout.VERTICAL);
        }

        void readDetails() {
            File file=new File(FilesStore.data(game),"filter-rows.tsv");
            if (file.length()>8*1024*1024) return;
            try (java.io.BufferedReader in=Files.newBufferedReader(file.toPath(),StandardCharsets.UTF_8)) {
                String[] header=in.readLine().split("\\t");
                long now=Long.parseLong(header[2]);
                for (String line;(line=in.readLine())!=null;) {
                    if (line.startsWith("-")) continue; // Source rows already matched by native code.
                    String[] fields=line.split("\\t",4);
                    int slot=Integer.parseInt(fields[0]);
                    if (slot<0 || slot>=details.length) continue;
                    details[slot]=new Detail(Integer.parseUnsignedInt(fields[1]),
                            Math.max(0,Long.parseLong(fields[2])-now),fields[3],details[slot]);
                }
                calendar=header[1].equals("1");
                live=true;
            } catch (Exception ignored) { java.util.Arrays.fill(details,null); }
        }

        int[] matching() {
            // Keep the date column and the month filter in sync with sorting.
            for (int i=0;i<dates.length;i++) {
                long selected=draft.selectedDate(runDates[i],firstDates[i]);
                if (dates[i]==selected) continue;
                dates[i]=selected;
                LocalDate date=Instant.ofEpochMilli(selected).atZone(ZoneOffset.UTC).toLocalDate();
                months[i]=date.getYear()*100+date.getMonthValue();
                release[i]=date.toString();
            }
            return draft.filter(tabType,names,search,tags,lineups,dates,details,favorites,months);
        }

        void restore() {
            if (kind==SUMMON_PAGE) rememberSummons(this);
            loadOptions(prefs,draft,live,calendar);
            boolean inherited=tabType==EXCHANGE && (available&EXCHANGE_HIDDEN)!=0;
            if (!draft.active() && pins.isEmpty() && !inherited) return;
            int[] visible=matching();
            if (visible.length==0 && inherited) {
                // The saved search only matched exchanges hidden by their sources.
                draft.reset();
                visible=matching();
            }
            if (visible.length>0) submit(draft,visible,!pins.isEmpty() || inherited);
            else if (kind>=SHOP_PAGE) submit(new GameFilterOptions(),visible,false);
        }

        void accept() {
            if (kind==SUMMON_PAGE) rememberSummons(this);
            prefs.edit().putStringSet("pins",pins).putString("character",draft.character)
                    .putString("series",draft.series).putString("query",draft.query)
                    .putInt("weapons",draft.weapons).putInt("selected",draft.selected)
                    .putInt("extra",draft.extra).putInt("year",draft.year).putInt("month",draft.month)
                    .putBoolean("thisRun",draft.thisRun)
                    .putInt("sort",draft.sort).putBoolean("descending",draft.descending)
                    .putBoolean("pinned",draft.pinned).putBoolean("soon",draft.soon).apply();
            submit(draft,matches,!pins.isEmpty() || matches.length<names.length);
        }

        static final int ROW=36;

        LinearLayout line(int height) {
            LinearLayout row = new LinearLayout(game);
            row.setGravity(Gravity.CENTER_VERTICAL);
            body.addView(row,-1,unit(height));
            return row;
        }

        void gap(int height) { body.addView(new View(game),-1,unit(height)); }

        void group(String name, BooleanSupplier unrestricted, Runnable clear) {
            if (body.getChildCount() > 0) gap(15);
            LinearLayout heading=line(26);
            heading.setBackgroundColor(0xff7c7762);
            TextView title=label(name,BLACK,15);
            title.setPadding(unit(12),0,unit(4),0);
            heading.addView(title,new LinearLayout.LayoutParams(0,-1,1));
            if (clear != null) {
                TextView all=choice(Texts.t(game,"ingame.filter.all"),HEADER,unrestricted,clear);
                all.setPadding(unit(30),0,0,0);
                all.setTextColor(BLACK);
                all.setContentDescription(name+" "+all.getText());
                heading.addView(all,unit(71),-1);
            }
            gap(9);
        }

        TextView choice(String text, Shape shape, BooleanSupplier checked, Runnable change) {
            TextView tab=button(text,shape,shape==HEADER ? 13 : shape==RADIO ? 15 : 14);
            tab.setGravity(Gravity.CENTER_VERTICAL);
            tab.setPadding(unit(33),0,unit(6),0);
            controls.add(() -> tab.setSelected(checked.getAsBoolean()));
            tab.setOnClickListener(v -> {
                change.run();
                refresh();
            });
            return tab;
        }

        void add(LinearLayout row, View v) {
            row.addView(v,new LinearLayout.LayoutParams(0,-1,1));
        }

        void options(String title, int mask, int columns, int[] flags, String... labels) {
            if ((available & mask)==0) return;
            group(title,() -> (draft.selected & mask)==0,() -> draft.selected &= ~mask);
            LinearLayout row=null;
            for (int i=0;i<flags.length;i++) {
                if ((available & flags[i])==0) continue;
                if (row==null || row.getChildCount()==columns) row=line(ROW);
                int flag=flags[i];
                TextView option=choice(labels[i],CHECK,() -> (draft.selected & flag)!=0,() -> draft.selected ^= flag);
                // Reserve a wider column for Paid Gems between Gems and Tickets.
                if (tabType==PREMIUM && mask==PRICE && (available & PRICE)==PRICE) {
                    float weight=flag==PAID ? 1.14f : flag==TICKETS ? 1 : .93f;
                    row.addView(option,new LinearLayout.LayoutParams(0,-1,weight));
                } else add(row,option);
            }
            if (row != null) while (row.getChildCount()<columns) add(row,new View(game));
        }

        String storyName(int flag) {
            return switch (flag) {
                case GIRL -> Texts.t(game,"ingame.filter.girl");
                case SUN -> Texts.t(game,"ingame.filter.sun");
                case MOON -> Texts.t(game,"ingame.filter.moon");
                case WORLD -> Texts.t(game,"ingame.filter.world");
                case MEMORIES -> Texts.t(game,"ingame.filter.memories");
                default -> "";
            };
        }

        void chapters() {
            int[] stories={GIRL,MEMORIES,SUN,MOON,WORLD};
            String[] titles=new String[stories.length];
            for (int i=0;i<stories.length;i++) titles[i]=storyName(stories[i]);
            // Unity already separates Girl and the two Sun/Moon sides.
            // A single story is a heading, not a checkbox that selects every row.
            boolean single=Integer.bitCount(available & STORY)==1 && (available & CHAPTER_NUMBERS)!=0;
            if (!single) options(Texts.t(game,"ingame.filter.story"),STORY,2,stories,titles);
            int[] numbers=new int[12];
            String[] labels=new String[12];
            for (int i=0;i<12;i++) {
                numbers[i]=chapterBit(i+1);
                labels[i]=Integer.toString(i+1);
                if (!TextUtils.isEmpty(chapterNames[i])) labels[i]+="  "+chapterNames[i];
            }
            options(single ? storyName(available & STORY) : Texts.t(game,"ingame.filter.chapter"),
                    CHAPTER_NUMBERS,2,numbers,labels);
        }

        void events() {
            options(Texts.t(game,"ingame.filter.event_series"),EVENT_SERIES,3,
                    new int[]{BLAZING,CASCADING,TEMPESTUOUS,AURORA,GLOOMY,COLLAB_EVENT},
                    Texts.t(game,"ingame.filter.blazing"),Texts.t(game,"ingame.filter.cascading"),
                    Texts.t(game,"ingame.filter.tempestuous"),Texts.t(game,"ingame.filter.aurora"),
                    Texts.t(game,"ingame.filter.gloomy"),Texts.t(game,"ingame.filter.crossover"));
            options(Texts.t(game,"ingame.filter.tier"),TIER,Integer.bitCount(available & TIER),
                    new int[]{STANDARD,BRONZE,SILVER,GOLD},
                    Texts.t(game,"ingame.filter.standard"),Texts.t(game,"ingame.filter.bronze"),
                    Texts.t(game,"ingame.filter.silver"),Texts.t(game,"ingame.filter.gold"));
            options(Texts.t(game,"ingame.filter.volume"),VOLUME,3,
                    new int[]{VOL1,VOL2,VOL3},
                    Texts.t(game,"ingame.filter.volume_n","n",1),Texts.t(game,"ingame.filter.volume_n","n",2),
                    Texts.t(game,"ingame.filter.volume_n","n",3));
        }

        void shops() {
            if (tabType==SHOP) {
                options(Texts.t(game,"ingame.filter.shop_type"),SHOP_TYPE,3,
                        new int[]{1,2,4,8,16,32},
                        Texts.t(game,"ingame.filter.gems"),Texts.t(game,"ingame.filter.packs"),
                        Texts.t(game,"ingame.filter.missions"),Texts.t(game,"ingame.filter.mama_choice"),
                        Texts.t(game,"ingame.filter.pass"),Texts.t(game,"ingame.filter.other"));
            } else {
                options(Texts.t(game,"ingame.filter.exchange_type"),SHOP_TYPE,3,
                        new int[]{2,4,8,16,32,64,128,1},
                        Texts.t(game,"ingame.filter.medals"),Texts.t(game,"ingame.filter.rare_medals"),
                        Texts.t(game,"ingame.filter.arena"),Texts.t(game,"ingame.filter.event"),
                        Texts.t(game,"ingame.filter.shards"),Texts.t(game,"ingame.filter.subjugation"),
                        Texts.t(game,"ingame.filter.mama_points"),Texts.t(game,"ingame.filter.other"));
            }
            options(Texts.t(game,"ingame.filter.refresh"),REFRESH,2,new int[]{512,1024,2048,256},
                    Texts.t(game,"ingame.filter.daily"),Texts.t(game,"ingame.filter.weekly"),
                    Texts.t(game,"ingame.filter.monthly"),Texts.t(game,"ingame.filter.no_refresh"));
        }

        void groups() {
            if (tabType==CHAPTER) chapters();
            else if (tabType==EVENT_SUMMON) events();
            else if (tabType==SHOP || tabType==EXCHANGE) shops();
            else if (tabType==PREMIUM) {
                options(Texts.t(game,"ingame.filter.cost"),PRICE,4,
                        new int[]{FREE,GEMS,PAID,TICKETS},
                        Texts.t(game,"ingame.filter.free"),Texts.t(game,"ingame.filter.gems"),
                        Texts.t(game,"ingame.filter.paid"),Texts.t(game,"ingame.filter.tickets"));
                options(Texts.t(game,"ingame.filter.format"),FORMAT,2,
                        new int[]{STEPS,GUARANTEED},
                        Texts.t(game,"ingame.filter.steps"),Texts.t(game,"ingame.filter.guaranteed"));
                options(Texts.t(game,"ingame.filter.campaign"),CAMPAIGN,2,
                        new int[]{CROSSOVER,FESTIVAL,ANNIVERSARY,ELEMENT},
                        Texts.t(game,"ingame.filter.crossover"),Texts.t(game,"ingame.filter.festival"),
                        Texts.t(game,"ingame.filter.anniversary"),Texts.t(game,"ingame.filter.element"));
            } else {
                options(Texts.t(game,"ingame.filter.quest_type"),FAMILY,3,
                        new int[]{RECORD,VARIATION,DAILY,GUERRILLA,CHARACTER,TOWER,BOARD,DUNGEON,OTHER},
                        Texts.t(game,"ingame.filter.record"),Texts.t(game,"ingame.filter.variation"),
                        Texts.t(game,"ingame.filter.daily"),Texts.t(game,"ingame.filter.guerrilla"),
                        Texts.t(game,"ingame.filter.character"),Texts.t(game,"ingame.filter.tower"),
                        Texts.t(game,"ingame.filter.board"),Texts.t(game,"ingame.filter.dungeon"),
                        Texts.t(game,"ingame.filter.other"));
                options(Texts.t(game,"ingame.filter.campaign"),EVENT,2,
                        new int[]{ONCE,COLLAB,CELEBRATION},
                        Texts.t(game,"ingame.filter.once"),Texts.t(game,"ingame.filter.crossover"),
                        Texts.t(game,"ingame.filter.anniversary"));
            }
        }

        void sortBy(int sort) {
            if (draft.sort==sort) return;
            if (sort>=DATE_ORDER || draft.sort>=DATE_ORDER) draft.descending=sort==DATE_ORDER;
            draft.sort=sort;
            rebuild(ORDER);
        }

        void order() {
            group(Texts.t(game,"ingame.filter.order"),null,null);
            LinearLayout row=line(46);
            add(row,choice(Texts.t(game,"ingame.filter.original"),RADIO,() -> draft.sort==GAME_ORDER,() -> sortBy(GAME_ORDER)));
            add(row,choice(Texts.t(game,"ingame.filter.alpha"),RADIO,() -> draft.sort==NAME_ORDER,() -> sortBy(NAME_ORDER)));
            boolean date=draft.sort==DATE_ORDER;
            if (hasDates) add(row,choice(Texts.t(game,"ingame.filter.date"),RADIO,() -> date,() -> sortBy(DATE_ORDER)));
            if (calendar) add(row,choice(Texts.t(game,"ingame.filter.ending"),RADIO,() -> draft.sort==END_ORDER,() -> sortBy(END_ORDER)));
            group(Texts.t(game,"ingame.filter.direction"),null,null);
            row=line(46);
            add(row,choice(date ? Texts.t(game,"ingame.filter.oldest") : draft.sort==END_ORDER ? Texts.t(game,"ingame.filter.soonest") : Texts.t(game,"ingame.filter.asc"),
                    RADIO,() -> !draft.descending,() -> draft.descending=false));
            add(row,choice(date ? Texts.t(game,"ingame.filter.newest") : draft.sort==END_ORDER ? Texts.t(game,"ingame.filter.latest") : Texts.t(game,"ingame.filter.desc"),
                    RADIO,() -> draft.descending,() -> draft.descending=true));
            if (!hasDates) return;
            group(Texts.t(game,"ingame.filter.date_source"),null,null);
            row=line(ROW);
            add(row,choice(Texts.t(game,"ingame.filter.first_release"),RADIO,() -> !draft.thisRun,() -> draft.thisRun=false));
            add(row,choice(Texts.t(game,"ingame.filter.this_run"),RADIO,() -> draft.thisRun,() -> draft.thisRun=true));
            group(Texts.t(game,"ingame.filter.year"),() -> draft.year==0,() -> draft.year=0);
            row=line(ROW);
            for (int i=2021;i<=2024;i++) {
                int y=i;
                add(row,choice(String.valueOf(y),CHECK,() -> draft.year==y,() -> draft.year=draft.year==y ? 0 : y));
            }
            group(Texts.t(game,"ingame.filter.month"),() -> draft.month==0,() -> draft.month=0);
            String[] labels=java.text.DateFormatSymbols.getInstance().getShortMonths();
            for (int i=0;i<12;i++) {
                if (i%4==0) row=line(ROW);
                int m=i+1;
                add(row,choice(labels[i],CHECK,() -> draft.month==m,() -> draft.month=draft.month==m ? 0 : m));
            }
        }

        void flags(int[] bits, int columns, String... labels) {
            LinearLayout row=null;
            for (int i=0;i<bits.length;i++) {
                if (i%columns==0) row=line(ROW);
                int bit=1<<bits[i];
                add(row,choice(labels[i],CHECK,() -> (draft.extra&bit)!=0,() -> draft.extra^=bit));
            }
            if (row!=null) while (row.getChildCount()<columns) add(row,new View(game));
        }

        void more() {
            if (tabType==SUBQUEST) {
                flags(new int[]{5,6},2,Texts.t(game,"ingame.filter.uncleared"),Texts.t(game,"ingame.filter.unfinished"));
                group(Texts.t(game,"ingame.filter.difficulty"),null,null);
                flags(new int[]{19,20,21,22},4,Texts.t(game,"ingame.filter.normal"),Texts.t(game,"ingame.filter.hard"),Texts.t(game,"ingame.filter.very_hard"),Texts.t(game,"ingame.filter.ex_hard"));
                group(Texts.t(game,"ingame.filter.stamina"),null,null);
                flags(new int[]{23,24,25,26},4,"0","1-10","11-20","21+");
                group(Texts.t(game,"ingame.filter.force"),null,null);
                flags(new int[]{27,28,29,30},2,Texts.t(game,"ingame.filter.up_to"),"30k-100k","100k-200k",Texts.t(game,"ingame.filter.over"));
            } else if (tabType==SHOP) {
                flags(new int[]{9,10,1,11},2,Texts.t(game,"ingame.filter.free"),Texts.t(game,"ingame.filter.sale"),Texts.t(game,"ingame.filter.stock"),Texts.t(game,"ingame.filter.limited"));
                group(Texts.t(game,"ingame.filter.price"),null,null);
                flags(new int[]{23,24,25,26},4,"1-999","1000-2999","3000-5999","6000+");
            } else if (tabType==EXCHANGE) {
                flags(new int[]{7,0,1,2,8},2,Texts.t(game,"ingame.filter.currency"),Texts.t(game,"ingame.filter.afford"),Texts.t(game,"ingame.filter.stock"),Texts.t(game,"ingame.filter.unowned"),Texts.t(game,"ingame.filter.miss_weapon"));
            } else {
                flags(new int[]{0,1},2,Texts.t(game,"ingame.filter.afford"),Texts.t(game,"ingame.filter.draws"));
                if (tabType==PREMIUM) flags(new int[]{3,2,31,4},2,Texts.t(game,"ingame.filter.four"),Texts.t(game,"ingame.filter.unowned"),Texts.t(game,"ingame.filter.has_pity"),Texts.t(game,"ingame.filter.pity"));
            }
            if (calendar) add(line(ROW),choice(Texts.t(game,"ingame.filter.soon"),CHECK,() -> draft.soon,() -> draft.soon=!draft.soon));
            if (tabType!=PREMIUM) {
                group(tabType==SHOP ? Texts.t(game,"ingame.filter.contents") : Texts.t(game,"ingame.filter.rewards"),null,null);
                flags(new int[]{12,13,14,15,16,17,18},3,Texts.t(game,"ingame.filter.gems"),Texts.t(game,"ingame.filter.reward_weapons"),Texts.t(game,"ingame.filter.reward_costumes"),
                        Texts.t(game,"ingame.filter.reward_materials"),Texts.t(game,"ingame.filter.reward_items"),Texts.t(game,"ingame.filter.reward_companions"),Texts.t(game,"ingame.filter.other"));
            }
        }

        void preview() {
            matches=matching();
            if (offset>=matches.length) offset=Math.max(0,(matches.length-1)/6*6);
            LinearLayout top=line(ROW);
            add(top,choice(Texts.t(game,"ingame.filter.favorites"),CHECK,() -> draft.pinned,() -> {
                draft.pinned=!draft.pinned;offset=0;rebuild(RESULTS);
            }));
            add(top,label(draft.thisRun ? Texts.t(game,"ingame.filter.pin_run") : Texts.t(game,"ingame.filter.pin"),SAND,13));
            for (int j=offset;j<Math.min(matches.length,offset+6);j++) {
                int i=matches[j];
                LinearLayout row=line(ROW);
                add(row,choice(titles[i],CHECK,() -> favorites[i],() -> {
                    if (favorites[i]) pins.remove(keys[i]); else pins.add(keys[i]);
                    favorites[i]=!favorites[i]; rebuild(RESULTS);
                }));
                row.addView(label(release[i],SAND,14),unit(103),-1);
            }
            LinearLayout nav=line(ROW);
            for (int step:new int[]{-6,6}) {
                TextView move=button(step<0 ? Texts.t(game,"ingame.filter.prev") : Texts.t(game,"ingame.filter.next"),BUTTON,14);
                move.setVisibility(offset+step>=0 && offset+step<matches.length ? View.VISIBLE : View.INVISIBLE);
                move.setOnClickListener(v -> {offset+=step;rebuild(RESULTS);});
                add(nav,move);
            }
        }

        void costumes() {
            LinearLayout row=null;
            group(Texts.t(game,"ingame.filter.preference"),() -> draft.weapons==0,() -> draft.weapons=0);
            int[] ids={1,3,6,5,2,4};
            String[] labels={Texts.t(game,"ingame.filter.short_sword"),Texts.t(game,"ingame.filter.long_sword"),
                    Texts.t(game,"ingame.filter.gun"),Texts.t(game,"ingame.filter.staff"),
                    Texts.t(game,"ingame.filter.spear"),Texts.t(game,"ingame.filter.fists")};
            for (int i=0;i<ids.length;i++) {
                if (i%3==0) row=line(48);
                int bit=1<<ids[i];
                TextView option=choice(labels[i],CHECK,() -> (draft.weapons & bit)!=0,() -> draft.weapons ^= bit);
                option.setPadding(unit(61),0,unit(2),0);
                ((FilterFrame)option.getBackground()).weapon(ids[i]);
                add(row,option);
            }
            gap(18);
            selector(HERO,draft.character);
            gap(12);
            selector(SERIES,draft.series);
        }

        String selectorLabel(int target) {
            return target==HERO ? Texts.t(game,"ingame.filter.hero") : Texts.t(game,"ingame.filter.series");
        }

        void selector(int target,String selected) {
            LinearLayout row=line(46);
            row.setBackground(new FilterFrame(scale(),PICKER));
            row.setPadding(unit(12),0,unit(32),0);
            TextView title=label(selectorLabel(target),SAND,15);
            row.addView(title,unit(167),-1);
            TextView current=label(selected.isEmpty() ? Texts.t(game,"ingame.filter.all") : selected,PAPER,14);
            current.setGravity(Gravity.END|Gravity.CENTER_VERTICAL);
            row.addView(current,new LinearLayout.LayoutParams(0,-1,1));
            row.setOnClickListener(v -> rebuild(target));
            FilterTouch.attach(row,scale());
        }

        void choose(boolean hero) {
            String selected=hero ? draft.character : draft.series;
            ArrayList<String> choices=new ArrayList<>(hero ? characters : series);
            choices.add(0,"");
            int columns=hero ? 3 : 2;
            group(selectorLabel(page),null,null);
            LinearLayout row=null;
            JSONObject ids=titles().optJSONObject("_portraits");
            for (int i=0;i<choices.size();i++) {
                if (i%columns==0) row=line(40);
                String value=choices.get(i);
                TextView tab=button(value.isEmpty() ? Texts.t(game,"ingame.filter.all") : value,RADIO,14);
                tab.setGravity(Gravity.CENTER_VERTICAL);
                tab.setPadding(unit(32),0,unit(3),0);
                tab.setSelected(selected.equals(value));
                if (hero && value.length()>10) tab.setMaxLines(2);
                if (hero && ids != null && ids.has(value)) {
                    if (!portraits.containsKey(value))
                        portraits.put(value,FilterPortraits.read(game,ids.optInt(value)));
                    Bitmap face=portraits.get(value);
                    if (face!=null) {
                        ((FilterFrame)tab.getBackground()).face(face);
                        tab.setPadding(unit(61),0,unit(2),0);
                    }
                }
                tab.setOnClickListener(v -> {
                    if (hero) draft.character=value;
                    else draft.series=value;
                    rebuild(COSTUMES);
                });
                add(row,tab);
                if (selected.equals(value)) {
                    int top=Math.max(0,i/columns*40-40);
                    scroll.post(() -> { if (page==HERO || page==SERIES) scroll.scrollTo(0,unit(top)); });
                }
            }
            while (row!=null && row.getChildCount()<columns) add(row,new View(game));
        }
        void rebuild(int next) {
            boolean changing=page!=-1;
            page=next;
            controls.clear();
            body.removeAllViews();
            scroll.scrollTo(0,0);
            switch (page) {
                case COSTUMES: costumes(); break;
                case HERO:
                case SERIES: choose(page==HERO); break;
                case ORDER: order(); break;
                case MORE: more(); break;
                case RESULTS: preview(); break;
                default: groups();
            }
            refresh();
            if (changing && ValueAnimator.areAnimatorsEnabled()) {
                body.setAlpha(.25f);
                body.setTranslationY(unit(4));
                body.animate().alpha(1).translationY(0).setDuration(125).start();
            }
        }

        void tab(LinearLayout row,String text,int target) {
            TextView tab=button(text,TAB,15);
            tab.setTag(target);
            tab.setPadding(unit(12),0,unit(12),0);
            tab.setOnClickListener(v -> rebuild(target));
            tabs.add(tab);
            add(row,tab);
        }

        void refresh() {
            draft.query=query.getText().toString();
            matches=matching();
            for (int i=0;i<tabs.size();i++) {
                TextView tab=tabs.get(i);
                int target=(int)tab.getTag();
                boolean current=target==(page==HERO || page==SERIES ? COSTUMES : page);
                boolean hasSelection=target==ORDER ? draft.sort!=GAME_ORDER || draft.descending || draft.year!=0 || draft.month!=0 || draft.thisRun
                        : target==MORE ? draft.extra!=0 || draft.soon : target==RESULTS ? draft.pinned
                        : target==COSTUMES ? draft.characterFilter() : draft.selected!=0;
                tab.setSelected(current);
                tab.setPadding(unit(hasSelection ? 6 : 12),0,unit(hasSelection ? 21 : 12),0);
                tab.setTextColor(current ? INK : SAND);
                ((FilterFrame)tab.getBackground()).edges((i==0 ? LEFT : 0)
                        | (i==tabs.size()-1 ? RIGHT : 0) | (hasSelection ? WARNING : 0));
            }
            for (Runnable update:controls) update.run();
            count.setText(matches.length+" / "+names.length);
            count.setTextColor(matches.length==0 ? 0xffd18d83 : SAND);
            apply.setEnabled(matches.length>0);
            apply.setAlpha(apply.isEnabled() ? 1f : .38f);
        }

        void finish(boolean accept) {
            if (closing || dialog!=box) return;
            closing=true;
            if (accept) accept();
            if (!ValueAnimator.areAnimatorsEnabled()) {
                box.dismiss();
                return;
            }
            content.animate().alpha(0).setDuration(110).withEndAction(box::dismiss).start();
        }

        void bar() {
            LinearLayout bar=new LinearLayout(game);
            bar.setGravity(Gravity.CENTER_VERTICAL);
            query.setSingleLine();
            query.setTextColor(PAPER);
            query.setHintTextColor(0xffaaa292);
            query.setHint(switch (tabType) {
                case CHAPTER -> Texts.t(game,"ingame.filter.chapter_hint");
                case EVENT_SUMMON -> Texts.t(game,"ingame.filter.event_hint");
                case SUBQUEST -> Texts.t(game,"ingame.filter.quest_hint");
                case SHOP -> Texts.t(game,"ingame.filter.shop_hint");
                case EXCHANGE -> Texts.t(game,"ingame.filter.exchange_hint");
                default -> Texts.t(game,"ingame.filter.summon_hint");
            });
            query.setBackground(new FilterFrame(scale(),SEARCH));
            query.setTextSize(TypedValue.COMPLEX_UNIT_PX,unit(14));
            query.setPadding(unit(29),0,unit(6),0);
            query.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_EXTRACT_UI
                    | android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
            query.setText(draft.query);
            query.setSelection(query.length());
            bar.addView(query,new LinearLayout.LayoutParams(0,unit(30),1));
            count.setGravity(Gravity.CENTER);
            bar.addView(count,unit(91),unit(30));
            TextView reset=button(Texts.t(game,"ingame.filter.reset"),BUTTON,16);
            reset.setTextColor(SAND);
            reset.setOnClickListener(v -> {
                draft.reset();
                query.setText("");
                rebuild(page==HERO || page==SERIES ? COSTUMES : page);
            });
            bar.addView(reset,unit(101),unit(30));
            content.addView(bar,-1,unit(44));
            query.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s,int start,int count,int after) {}
                public void afterTextChanged(Editable s) {
                    draft.query=s.toString();
                    if (page==RESULTS) {offset=0;rebuild(RESULTS);} else refresh();
                }
                public void onTextChanged(CharSequence s,int start,int before,int count) {}
            });
        }

        void show() {
            dialog=box;
            box.setOnDismissListener(d -> {
                if (dialog!=box) return;
                dialog=null;
                ping=SystemClock.uptimeMillis();
            });
            box.setOnKeyListener((d,code,e) -> {
                if (code!=android.view.KeyEvent.KEYCODE_BACK) return false;
                if (e.getAction()==android.view.KeyEvent.ACTION_UP) {
                    if (page==HERO || page==SERIES) rebuild(COSTUMES);
                    else finish(false);
                }
                return true;
            });
            content.setOrientation(LinearLayout.VERTICAL);
            content.setBackground(new FilterFrame(scale(),PANEL));
            content.setPadding(unit(28),0,unit(28),0);
            content.setFocusableInTouchMode(true);
            String heading=switch (tabType) {
                case CHAPTER -> Texts.t(game,"ingame.filter.chapters");
                case EVENT_SUMMON -> Texts.t(game,"ingame.filter.events");
                case SUBQUEST -> Texts.t(game,"ingame.filter.quests");
                case SHOP -> Texts.t(game,"ingame.filter.shop");
                case EXCHANGE -> Texts.t(game,"ingame.filter.exchange");
                default -> Texts.t(game,"ingame.filter.summons");
            };
            TextView title=label(heading,SAND,22);
            title.setGravity(Gravity.CENTER);
            title.setPadding(unit(105),unit(3),unit(105),0);
            title.setAutoSizeTextTypeUniformWithConfiguration(unit(13),unit(22),1,TypedValue.COMPLEX_UNIT_PX);
            title.setBackground(new FilterFrame(scale(),TITLE));
            content.addView(title,-1,unit(56));

            LinearLayout tabs=new LinearLayout(game);
            tab(tabs,tabType==PREMIUM ? Texts.t(game,"ingame.filter.banners") : Texts.t(game,"ingame.filter.open"),OFFERS);
            boolean hasCostumes=tabType==PREMIUM && !characters.isEmpty();
            if (hasCostumes) tab(tabs,Texts.t(game,"ingame.filter.costumes"),COSTUMES);
            if (live) tab(tabs,Texts.t(game,"ingame.filter.more"),MORE);
            tab(tabs,Texts.t(game,"ingame.filter.sort"),ORDER);
            tab(tabs,Texts.t(game,"ingame.filter.results"),RESULTS);
            content.addView(tabs,-1,unit(29));
            content.addView(new View(game),-1,unit(12));
            scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
            scroll.setVerticalScrollBarEnabled(false);
            scroll.addView(body);
            body.setPadding(0,0,unit(7),0);
            content.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
            View rule=new View(game);
            rule.setBackgroundColor(0xff342e29);
            content.addView(rule,-1,Math.max(1,unit(.5f)));
            bar();

            LinearLayout footer=new LinearLayout(game);
            footer.setGravity(Gravity.CENTER);
            footer.setPadding(0,0,0,unit(8));
            TextView cancel=button(Texts.t(game,"ingame.filter.cancel"),CLOSE,19);
            cancel.setOnClickListener(v -> finish(false));
            apply.setSelected(true);
            apply.setTextColor(INK);
            apply.setOnClickListener(v -> finish(true));
            footer.addView(cancel,unit(195),unit(36));
            footer.addView(new View(game),unit(14),1);
            footer.addView(apply,unit(195),unit(36));
            content.addView(footer,-1,unit(60));
            rebuild(hasCostumes && draft.characterFilter() ? COSTUMES : OFFERS);

            FrameLayout stage=new FrameLayout(game) {
                @Override protected void onMeasure(int w,int h) {
                    // Keep the footer and live count above the software keyboard.
                    int height = Math.min(unit(488),View.MeasureSpec.getSize(h));
                    content.getLayoutParams().height=height;
                    super.onMeasure(w,h);
                }
            };
            stage.setOnClickListener(v -> finish(false));
            content.setClickable(true);
            stage.addView(content,new FrameLayout.LayoutParams(unit(490),unit(488),Gravity.CENTER));
            box.setContentView(stage);
            Window w=box.getWindow();
            w.setBackgroundDrawableResource(android.R.color.transparent);
            w.setDimAmount(.69f);
            w.setWindowAnimations(0);
            // Match Unity's immersive window before the dialog can take focus.
            w.addFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE);
            w.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN);
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                    | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
            w.setLayout(-1,-1);
            box.show();
            w.clearFlags(WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE);
            if (ValueAnimator.areAnimatorsEnabled()) {
                content.setAlpha(0f);
                content.animate().alpha(1).setDuration(130).start();
                scroll.setAlpha(0f);
                scroll.setTranslationY(unit(11));
                scroll.animate().alpha(1).translationY(0).setStartDelay(75).setDuration(155).start();
            }
        }
    }
}
