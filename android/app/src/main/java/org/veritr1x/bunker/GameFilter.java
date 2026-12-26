package org.veritr1x.bunker;

import static org.veritr1x.bunker.FilterFrame.*;
import static org.veritr1x.bunker.FilterFrame.Shape.*;
import static org.veritr1x.bunker.GameFilterOptions.*;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.content.Context;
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
import java.util.Locale;
import java.util.TreeSet;
import java.util.function.BooleanSupplier;

// Attached to the Unity game window. No overlay permission, server filtering,
// persisted selection or synthetic taps. Only the list currently on screen
// can answer a search request or accept the result.
final class GameFilter {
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
    private int pending, requestedGeneration;
    private Dialog dialog;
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
        FilterTouch.attach(v,scale(),shape==BUTTON || shape==CLOSE);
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

    // Subquests stays beside its title. Summons sits between Collection and Rates,
    // where the game shows its Skills button on some summons: there the Filter
    // stands under Collection (1) or under Rates (3), whichever Mama's words do not
    // hang from, or in Collection's place where Collection is hidden (2).
    private void place() {
        if (kind == 0 || open.getParent() == null) return;
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams)open.getLayoutParams();
        boolean quests = kind == 2;
        params.gravity = Gravity.TOP | (quests ? Gravity.LEFT : Gravity.RIGHT);
        params.leftMargin = quests ? unit(224) : 0;
        params.width = unit(quests ? 56 : 84);
        params.height = unit(quests ? 29 : 28);
        params.rightMargin = quests ? 0 : unit(skills == 0 ? 111 : skills == 3 ? 26 : 229);
        params.topMargin = unit(quests ? 16 : skills == 1 || skills == 3 ? 116 : 74);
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
        }
        kind = page;
        generation = token;
        boolean entering = open.getVisibility() != View.VISIBLE;
        open.setVisibility(page == 0 || covered ? View.GONE : View.VISIBLE);
        if (page == 0) return;
        boolean quests = page == 2;
        open.setAutoSizeTextTypeUniformWithConfiguration(unit(10),unit(quests?13:16),1,TypedValue.COMPLEX_UNIT_PX);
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
                    && !f.game.isFinishing() && !f.game.isDestroyed()) f.new Options(label,rows,ids,types).show();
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

    private void submit(GameFilterOptions changes, int[] visible) {
        applied = changes;
        indices = changes.active() ? visible : new int[0];
        open.setSelected(applied.active());
        request(-2);
    }

    // Local catalog data wins over the packaged cross-region fallback.
    // Read once per dialog so switching calendars can update featured sets.
    private JSONObject featured() {
        File file = new File(FilesStore.data(game),"summon-filter.json");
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
        static final int OFFERS=0, COSTUMES=1, ORDER=2, HERO=3, SERIES=4;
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

        Options(int label, String[] rows, int[] ids, int[] types) {
            tabType = kind == 2 ? SUBQUEST : (label == CHAPTER || label == EVENT_SUMMON ? label : PREMIUM);
            boolean summons = tabType != SUBQUEST;
            names = new String[rows.length];
            search = new String[rows.length];
            tags = new int[rows.length];
            lineups = new Costume[rows.length][];
            JSONObject traits = tabType==PREMIUM ? titles().optJSONObject("_traits") : null;
            JSONObject featured = tabType==PREMIUM ? featured() : null;
            for (int i=0; i<rows.length; i++) {
                String key = rows[i] == null ? "" : rows[i].replaceAll("<[^>]+>","").trim();
                JSONArray info = summons ? titles().optJSONArray(key) : null;
                String name = info != null ? info.optString(0) : key.replace('_',' ');
                names[i] = name.toLowerCase(Locale.ROOT);
                String extra = info != null ? info.optString(1) : "";
                tags[i] = switch (tabType) {
                    case CHAPTER -> chapterTags(key);
                    case EVENT_SUMMON -> eventTags(key,names[i]);
                    case SUBQUEST -> questTags(types[i],ids[i],names[i]);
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

        void groups() {
            if (tabType==CHAPTER) chapters();
            else if (tabType==EVENT_SUMMON) events();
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

        void order() {
            group(Texts.t(game,"ingame.filter.order"),null,null);
            LinearLayout row=line(46);
            add(row,choice(Texts.t(game,"ingame.filter.original"),RADIO,() -> !draft.alphabetical,() -> draft.alphabetical=false));
            add(row,choice(Texts.t(game,"ingame.filter.alpha"),RADIO,() -> draft.alphabetical,() -> draft.alphabetical=true));
            group(Texts.t(game,"ingame.filter.direction"),null,null);
            row=line(46);
            add(row,choice(Texts.t(game,"ingame.filter.asc"),RADIO,() -> !draft.descending,() -> draft.descending=false));
            add(row,choice(Texts.t(game,"ingame.filter.desc"),RADIO,() -> draft.descending,() -> draft.descending=true));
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
            FilterTouch.attach(row,scale(),false);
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
            matches=draft.filter(tabType,names,search,tags,lineups);
            for (int i=0;i<tabs.size();i++) {
                TextView tab=tabs.get(i);
                int target=(int)tab.getTag();
                boolean current=target==(page==HERO || page==SERIES ? COSTUMES : page);
                boolean hasSelection=target==ORDER ? draft.alphabetical || draft.descending
                        : target==COSTUMES ? draft.characterFilter() : draft.selected!=0;
                tab.setSelected(current);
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
            if (accept) submit(draft,matches);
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
                public void afterTextChanged(Editable s) { refresh(); }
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
            tab(tabs,Texts.t(game,"ingame.filter.sort"),ORDER);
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
