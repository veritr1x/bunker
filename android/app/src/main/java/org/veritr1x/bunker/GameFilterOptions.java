package org.veritr1x.bunker;

import java.util.Arrays;
import java.util.Locale;
import java.util.regex.Pattern;

// Categories within a row are alternatives. Separate rows narrow each other.
final class GameFilterOptions {
    // Price and step flags come from filter_offer in in_game_filter.h.
    static final int FREE=1, PAID=2, STEPS=4, CROSSOVER=8, FESTIVAL=16, ANNIVERSARY=32,
            GUARANTEED=64, GEMS=128, TICKETS=256, ELEMENT=512;
    static final int PRICE = FREE | GEMS | PAID | TICKETS;
    static final int FORMAT = STEPS | GUARANTEED;
    static final int CAMPAIGN = CROSSOVER | FESTIVAL | ANNIVERSARY | ELEMENT;
    static final int DAILY=1, RECORD=2, VARIATION=4, TOWER=8, BOARD=16, DUNGEON=32,
            OTHER=64, CHARACTER=128, GUERRILLA=256, ONCE=512, COLLAB=1024, CELEBRATION=2048;
    static final int FAMILY = DAILY | RECORD | VARIATION | TOWER | BOARD | DUNGEON | OTHER | CHARACTER | GUERRILLA;
    static final int EVENT = ONCE | COLLAB | CELEBRATION;

    // GachaLabelType, with zero reserved for the separate Subquests presenter.
    static final int SUBQUEST=0, PREMIUM=1, EVENT_SUMMON=2, CHAPTER=3;
    static final int GIRL=1, SUN=2, MOON=4, WORLD=8, MEMORIES=16;
    static final int STORY=GIRL | SUN | MOON | WORLD | MEMORIES;
    static final int CHAPTER_NUMBERS=0xfff << 5;
    static final int BLAZING=1, CASCADING=2, TEMPESTUOUS=4, AURORA=8, GLOOMY=16, COLLAB_EVENT=32;
    static final int EVENT_SERIES=BLAZING | CASCADING | TEMPESTUOUS | AURORA | GLOOMY | COLLAB_EVENT;
    static final int STANDARD=64, BRONZE=128, SILVER=256, GOLD=512;
    static final int TIER=STANDARD | BRONZE | SILVER | GOLD;
    static final int VOL1=1024, VOL2=2048, VOL3=4096;
    static final int VOLUME=VOL1 | VOL2 | VOL3;

    private static final Pattern VOLUME_NAME = Pattern.compile("\\bvol\\.\\s*([123])\\b");
    private static final Pattern PER_DAY = Pattern.compile("once[\\s-]per[\\s-]day|1日1回");
    private static final Pattern COLLABORATION = Pattern.compile("\\bcrossover\\b|コラボ");
    private static final Pattern ANNIVERSARY_NAME = Pattern.compile("\\banniversary\\b|周年");
    private static final Pattern SPACES = Pattern.compile("\\s+");
    static final class Costume {
        final String character, series;
        final int stars, weapon;

        Costume(String character, String series, int stars, int weapon) {
            this.character = character;
            this.series = series;
            this.stars = stars;
            this.weapon = weapon;
        }
    }

    String character = "", series = "";
    int stars, weapons;
    int selected;
    boolean alphabetical, descending;
    String query = "";

    GameFilterOptions() {}
    GameFilterOptions(GameFilterOptions other) {
        character = other.character;
        series = other.series;
        stars = other.stars;
        weapons = other.weapons;
        selected = other.selected;
        alphabetical = other.alphabetical;
        descending = other.descending;
        query = other.query;
    }

    boolean characterFilter() {
        return !character.isEmpty() || !series.isEmpty() || stars != 0 || weapons != 0;
    }

    boolean active() { return selected != 0 || alphabetical || descending || characterFilter() || !query.trim().isEmpty(); }

    void reset() {
        character = series = query = "";
        stars = weapons = selected = 0;
        alphabetical = descending = false;
    }

    private boolean matchesCostume(Costume[] lineup) {
        if (lineup == null) return false;
        // A single costume has to satisfy every active row.
        for (Costume c : lineup) {
            if (!character.isEmpty() && !character.equals(c.character)) continue;
            if (!series.isEmpty() && !series.equals(c.series)) continue;
            if (stars != 0 && (stars & (1 << c.stars)) == 0) continue;
            if (weapons != 0 && (weapons & (1 << c.weapon)) == 0) continue;
            return true;
        }
        return false;
    }

    static int summonTags(String key, String title, int live) {
        if (key.startsWith("step_up_")) live |= STEPS;
        if (title.contains("crossover")) live |= CROSSOVER;
        if (title.contains("festival")) live |= FESTIVAL;
        if (title.contains("anniversary")) live |= ANNIVERSARY;
        if (title.contains("guaranteed")) live |= GUARANTEED;
        if (title.contains("elemental")) live |= ELEMENT;
        return live;
    }

    static int chapterTags(String key) {
        if (key.equals("chapter_ex")) return MEMORIES;
        if (!key.startsWith("chapter_")) return 0;
        int n;
        try { n = Integer.parseInt(key.substring(8)); }
        catch (NumberFormatException invalid) { return 0; }
        if (n < 1 || n > 25) return 0;
        // Assets 13–18 and 19–24 are the two routes. Each route swaps
        // between Sun and Moon halfway through its six chapters.
        if (n <= 12) return GIRL | chapterBit(n);
        if (n == 25) return WORLD | chapterBit(1);
        int number = (n - 13) % 6 + 1;
        boolean sun = (n <= 18) == (number <= 3);
        return (sun ? SUN : MOON) | chapterBit(number);
    }

    static int chapterBit(int n) { return 1 << (n+4); }

    static int eventTags(String key, String title) {
        // The English catalog shortens three Variation names on the cards.
        int tags = 0;
        if (title.contains("blazing") || key.startsWith("event_331_")) tags |= BLAZING;
        if (title.contains("cascading")) tags |= CASCADING;
        if (title.contains("tempestuous") || key.startsWith("event_313_")) tags |= TEMPESTUOUS;
        if (title.contains("aurora")) tags |= AURORA;
        if (title.contains("gloomy") || key.startsWith("event_315_")) tags |= GLOOMY;
        if (title.contains("crossover") || title.contains("parrah-noya") || title.contains("nelgel"))
            tags |= COLLAB_EVENT;
        tags |= title.contains("bronze") ? BRONZE : title.contains("silver") ? SILVER
                : title.contains("gold") ? GOLD : STANDARD;
        java.util.regex.Matcher volume = VOLUME_NAME.matcher(title);
        if (volume.find()) tags |= VOL1 << (volume.group(1).charAt(0) - '1');
        return tags;
    }

    static int questTags(int type, int id, String title) {
        // EventQuestType groups translated chapter names and grouped tabs alike.
        int tags = switch (type) {
            case 1 -> RECORD;
            case 2 -> VARIATION;
            case 3 -> DUNGEON;
            case 4 -> DAILY;
            case 5 -> GUERRILLA;
            case 6 -> CHARACTER;
            case 10 -> TOWER;
            case 12 -> BOARD;
            default -> OTHER;
        };
        if (id == 11 || (id <= 0 && tags == OTHER)) tags = DAILY;
        if (PER_DAY.matcher(title).find() || id == 11) tags |= ONCE;
        if (COLLABORATION.matcher(title).find()) tags |= COLLAB;
        if (ANNIVERSARY_NAME.matcher(title).find()) tags |= CELEBRATION;
        return tags;
    }

    private boolean matches(int tags, int group) {
        return (selected & group) == 0 || (tags & selected & group) != 0;
    }

    private boolean matchesRow(int tab, int tags) {
        return switch (tab) {
            case CHAPTER -> matches(tags,STORY) && matches(tags,CHAPTER_NUMBERS);
            case EVENT_SUMMON -> matches(tags,EVENT_SERIES) && matches(tags,TIER) && matches(tags,VOLUME);
            case SUBQUEST -> matches(tags,FAMILY) && matches(tags,EVENT);
            default -> matches(tags,PRICE) && matches(tags,FORMAT) && matches(tags,CAMPAIGN);
        };
    }

    int[] filter(int tab, String[] names, String[] search, int[] tags, Costume[][] lineups) {
        String text = SPACES.matcher(query.trim().toLowerCase(Locale.ROOT)).replaceAll(" ");
        String[] words = text.split(" ");
        Integer[] result = new Integer[names.length];
        int n = 0;
        outer: for (int i=0; i<names.length; i++) {
            if (!matchesRow(tab,tags[i])) continue;
            if (tab == PREMIUM && characterFilter() && (lineups == null || !matchesCostume(lineups[i]))) continue;
            for (String word : words) if (!search[i].contains(word)) continue outer;
            result[n++] = i;
        }
        if (alphabetical) Arrays.sort(result,0,n,(a,b) -> names[a].compareToIgnoreCase(names[b]));
        int[] visible = new int[n];
        for (int i=0; i<n; i++) visible[i] = result[descending ? n-1-i : i];
        return visible;
    }
}
