package org.veritr1x.bunker;

import android.content.Context;
import android.icu.text.NumberFormat;
import android.icu.text.PluralRules;
import android.icu.util.ULocale;
import android.util.JsonReader;
import android.util.JsonToken;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * The launcher's words: the English catalogue packed into the APK (translations/bunker/en.json, as
 * lunar/bunker_en.json) with the pack Pod Programs activated over it (the server's translation/active.json, the file
 * Pod Programs and the Archive read). One language for Bunker: the phone's own language is never used.
 * Plural rules and numbers are the device's CLDR data for the pack's language, with Latin digits.
 */
final class Texts {
    private Texts() { }

    static final long MAX_PACK = 64L * 1024 * 1024;  // a loaded pack is untrusted: larger ones are ignored (bunker_language.MAX_PACK_BYTES)
    // The launcher's own part of a pack. The game's texts make a full pack some 15 MB; they are passed over, never held.
    static final long MAX_WORDS = 8 * 1024 * 1024;
    // A language tag as bunker_language.CODE accepts it ("pt-BR", "zh-Hans").
    private static final Pattern CODE = Pattern.compile("[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}");

    private static Map<String, String> english;
    private static BunkerText text;
    private static String language = "en";
    private static Locale locale = Locale.ENGLISH;
    private static String stamp;
    private static Context app;  // for calls without a Context (Python asking the service after it ended)
    private static long checked;  // when the pack file was last looked at
    private static int generation;

    static String t(Context c, String key, Object... pairs) { return current(c).t(key, pairs); }
    static String tOr(Context c, String key, String fallback, Object... pairs) { return current(c).tOr(key, fallback, pairs); }
    static String count(Context c, String key, long n, Object... pairs) { return current(c).count(key, n, pairs); }
    static String[] around(Context c, String key, String slot, Object... pairs) { return current(c).around(key, slot, pairs); }
    static String number(Context c, double n) { return current(c).number(n); }
    /** A size, written as every size in the launcher (BunkerText.size). */
    static String size(Context c, long bytes) { return current(c).size(bytes); }
    /** Words set earlier (Said.text) put in words now; any other message as it is. */
    static String said(Context c, String said) { return Said.in(current(c), said); }

    /** As said, in English whatever the pack: for logs, which stay English for bug reports. */
    static synchronized String inEnglish(String said) { return Said.in(englishOnly(), said); }

    /** error as it should be logged: its references in English (Said.forLog). */
    static synchronized Throwable forLog(Throwable error) { return Said.forLog(error, englishOnly()); }

    private static BunkerText englishOnly;

    private static BunkerText englishOnly() {
        current(null);
        if (english == null) return new BunkerText(new HashMap<>(), null, ENGLISH_RULE, n -> String.valueOf((long) n));
        if (englishOnly == null) {
            final NumberFormat format = NumberFormat.getInstance(ULocale.US);
            format.setMaximumFractionDigits(3);
            englishOnly = new BunkerText(english, null, ENGLISH_RULE, n -> { synchronized (format) { return format.format(n); } });
        }
        return englishOnly;
    }

    /** text in capitals, the pack's language's way ("İ" in Turkish). */
    static String upper(Context c, String text) {
        current(c);
        synchronized (Texts.class) { return text.toUpperCase(locale); }
    }

    /** The language of the words (a BCP 47 tag), "en" without a pack. */
    static synchronized String language(Context c) { current(c); return language; }

    /** Which words are in use: a number that changes each time the pack is read again (a language chosen in
     *  Pod Programs). A screen or notification built at another number should build itself again. */
    static synchronized int generation(Context c) { current(c); return generation; }

    /** The words in use; c may be null (the application context of an earlier call is used; with none yet,
     *  keys are shown). Any lookup notices a new pack: the file is looked at at most once a second. */
    private static synchronized BunkerText current(Context c) {
        if (c != null && app == null) app = c.getApplicationContext();
        if (app == null) return new BunkerText(new HashMap<>(), null, ENGLISH_RULE, n -> String.valueOf((long) n));
        if (text == null) { load(app); return text; }
        if (android.os.SystemClock.elapsedRealtime() - checked >= 1000) {
            checked = android.os.SystemClock.elapsedRealtime();
            if (!stampOf(pack(app)).equals(stamp)) load(app);
        }
        return text;
    }

    private static final BunkerText.Plurals ENGLISH_RULE = new BunkerText.Plurals() {
        public String category(long n) { return n == 1 ? "one" : "other"; }
        public Set<String> categories() { return new HashSet<>(java.util.Arrays.asList("one", "other")); }
    };

    private static File pack(Context c) { return new File(FilesStore.root(c.getApplicationContext()), "translation/active.json"); }

    private static String stampOf(File f) { return f.isFile() ? f.length() + ":" + f.lastModified() : "none"; }

    private static void load(Context c) {
        Context app = c.getApplicationContext();
        if (english == null) english = readEnglish(app);
        File file = pack(app);
        stamp = stampOf(file);
        checked = android.os.SystemClock.elapsedRealtime();
        generation++;
        Map<String, String> words = new HashMap<>();
        String tag = "en";
        if (file.isFile() && file.length() <= MAX_PACK) {
            try (JsonReader pack = new JsonReader(new InputStreamReader(new BufferedInputStream(new FileInputStream(file), 1 << 16), StandardCharsets.UTF_8))) {
                String said = "";
                long held = 0;
                pack.beginObject();
                while (pack.hasNext()) {
                    String part = pack.nextName();
                    if (part.equals("bunker") && pack.peek() == JsonToken.BEGIN_OBJECT) {
                        pack.beginObject();
                        while (pack.hasNext()) {
                            String key = pack.nextName();
                            if (pack.peek() != JsonToken.STRING) { pack.skipValue(); continue; }
                            String value = pack.nextString();
                            if (value.isEmpty()) continue;
                            held += key.length() + value.length();
                            if (held > MAX_WORDS) throw new IOException("too large");
                            words.put(key, value);
                        }
                        pack.endObject();
                    } else if (part.equals("language") && pack.peek() == JsonToken.STRING) {
                        said = pack.nextString();
                    } else {
                        pack.skipValue();  // the game's and the master data's texts
                    }
                }
                pack.endObject();
                if (!words.isEmpty() && CODE.matcher(said).matches()) tag = said;
            } catch (Exception | OutOfMemoryError broken) {
                android.util.Log.w("LunarTear", "Language pack unreadable: English", broken);
                words.clear();
            }
        }
        language = tag;
        locale = Locale.forLanguageTag(tag);
        ULocale where = ULocale.forLanguageTag(tag);
        final PluralRules rule = PluralRules.forLocale(where);
        final Set<String> categories = new HashSet<>();
        for (long n = 0; n < 1200; n++) categories.add(rule.select(n));
        final Set<String> fixed = Collections.unmodifiableSet(categories);
        final NumberFormat format = NumberFormat.getInstance(new ULocale(where.toLanguageTag().replace('-', '_') + "@numbers=latn"));
        format.setMaximumFractionDigits(3);
        text = new BunkerText(english, words, new BunkerText.Plurals() {
            public String category(long n) { return rule.select(n); }
            public Set<String> categories() { return fixed; }
        }, n -> { synchronized (format) { return format.format(n); } });
    }

    private static Map<String, String> readEnglish(Context app) {
        Map<String, String> words = new HashMap<>();
        try (InputStream in = app.getAssets().open("lunar/bunker_en.json")) {
            JSONObject all = new JSONObject(new String(read(in, Long.MAX_VALUE), StandardCharsets.UTF_8));
            for (Iterator<String> keys = all.keys(); keys.hasNext(); ) {
                String key = keys.next();
                words.put(key, all.optString(key));
            }
        } catch (Exception broken) {
            android.util.Log.e("LunarTear", "Bunker's catalogue is missing from the APK", broken);
        }
        return words;
    }

    private static byte[] read(InputStream in, long limit) throws IOException {
        try (InputStream source = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[65536];
            for (int got; (got = source.read(buffer)) > 0; ) {
                out.write(buffer, 0, got);
                if (out.size() > limit) throw new IOException("too large");
            }
            return out.toByteArray();
        }
    }
}
