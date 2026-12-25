"""The filter submits original Unity row indices in the requested order."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

JAVA = Path(__file__).resolve().parents[1] / "app/src/main/java/org/veritr1x/bunker/GameFilterOptions.java"
HAVE_JDK = bool(shutil.which("javac") and shutil.which("java"))


@pytest.mark.skipif(not HAVE_JDK, reason="JDK required")
class TestGameFilter:
    def test_filter_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = Path(tmp) / "Check.java"
            runner.write_text(
                """
package org.veritr1x.bunker;

import static org.veritr1x.bunker.GameFilterOptions.*;
import java.util.Arrays;

class Check {
    static void expect(int[] actual, int... expected) {
        if (!Arrays.equals(actual, expected)) throw new AssertionError(Arrays.toString(actual));
    }

    public static void main(String[] args) {
        GameFilterOptions o = new GameFilterOptions();
        String[] names = {"festival", "crossover", "crossover", "festival"};
        String[] text = {"festival #139 gayle", "monthly 2b", "2b #56", "festival gayle"};
        int[] offers = {summonTags("limited_139", names[0], FREE | TICKETS),
            summonTags("step_up_21", names[1], PAID), summonTags("limited_56",names[2], GEMS),
            summonTags("limited_140", names[3], TICKETS)};
        expect(o.filter(PREMIUM,names,text,offers,null), 0,1,2,3);
        o.selected = FREE | PAID | GEMS;
        o.alphabetical = true;
        expect(o.filter(PREMIUM,names,text,offers,null), 1,2,0);
        o.descending = true;
        expect(o.filter(PREMIUM,names,text,offers,null),0,2,1);
        GameFilterOptions reversed = new GameFilterOptions(o);
        reversed.alphabetical = false;
        expect(reversed.filter(PREMIUM,names,text,offers,null),2,1,0);
        reversed.reset();
        if (reversed.active()) throw new AssertionError();
        o.descending = false;
        o.selected |= CROSSOVER | STEPS;
        expect(o.filter(PREMIUM,names,text,offers,null), 1);
        o.query = " 2B  MONTHLY ";
        expect(o.filter(PREMIUM,names,text,offers,null), 1);
        o.query = "Gayle";
        expect(o.filter(PREMIUM,names,text,offers,null));
        o.selected = FREE;
        expect(o.filter(PREMIUM,names,text,offers,null), 0);
        offers[0] = summonTags("limited_139", names[0], TICKETS);
        expect(o.filter(PREMIUM,names,text,offers,null));

        o = new GameFilterOptions();
        Costume hunter = new Costume("Gayle","Abstract",1);
        Costume android = new Costume("2B","Shattered",1);
        Costume oddity = new Costume("Emil","Puzzling",5);
        Costume[][] rows = {{hunter,android,oddity},{hunter,oddity},{android},null};
        o.character = "Gayle";
        o.series = "Shattered";
        expect(o.filter(PREMIUM,names,text,offers,rows));
        o.series = "";
        expect(o.filter(PREMIUM,names,text,offers,rows),0,1);
        o.weapons = 1 << 5;
        expect(o.filter(PREMIUM,names,text,offers,rows));
        o.character = "";
        o.weapons |= 1 << 1;
        o.series = "Shattered";
        expect(o.filter(PREMIUM,names,text,offers,rows),0,2);
        o.selected = GEMS;
        GameFilterOptions saved = new GameFilterOptions(o);
        o.reset();
        if (o.active()) throw new AssertionError();
        expect(o.filter(PREMIUM,names,text,offers,rows),0,1,2,3);
        expect(saved.filter(PREMIUM,names,text,offers,rows),2);

        int[] chapters = {chapterTags("chapter_1"), chapterTags("chapter_13"),
            chapterTags("chapter_19"), chapterTags("chapter_ex")};
        o.selected = SUN | MOON | chapterBit(1);
        expect(o.filter(CHAPTER,names,text,chapters,null),1,2);
        o.selected = MOON | chapterBit(1);
        expect(o.filter(CHAPTER,names,text,chapters,null),2);
        o.selected = MEMORIES;
        expect(o.filter(CHAPTER,names,text,chapters,null),3);
        if (chapterTags("chapter_12") != (GIRL | chapterBit(12)) ||
            chapterTags("chapter_16") != (MOON | chapterBit(4)) ||
            chapterTags("chapter_24") != (SUN | chapterBit(6)) ||
            chapterTags("chapter_47") != 0) throw new AssertionError();

        int[] events = {eventTags("event_315_11","g. a. aberration summon:silver lv.1"),
            eventTags("event_319_21","gold puppets parrah-noya summons vol. 2 lv.1"),
            eventTags("event_334_01","nelgel the netherfiend summons vol.2 lv.1"),
            eventTags("event_331_01","b. resentful witch summons: bronze lv.1")};
        o.selected = GLOOMY | SILVER;
        expect(o.filter(EVENT_SUMMON,names,text,events,null),0);
        o.selected = COLLAB_EVENT | VOL2;
        expect(o.filter(EVENT_SUMMON,names,text,events,null),1,2);
        o.selected |= STANDARD;
        expect(o.filter(EVENT_SUMMON,names,text,events,null),2);
        o.selected = BLAZING | BRONZE;
        expect(o.filter(EVENT_SUMMON,names,text,events,null),3);
        o.reset();
        expect(o.filter(EVENT_SUMMON,names,text,events,null),0,1,2,3);

        int[] quests = {questTags(1,501,"record"), questTags(2,300,"variation"),
            questTags(9,400011,"japanese 1st anniversary  once per day quest"), questTags(10,0,"")};
        o.selected = RECORD | TOWER;
        expect(o.filter(SUBQUEST,names,text,quests,null), 0,3);
        o.selected = ONCE | COLLAB;
        expect(o.filter(SUBQUEST,names,text,quests,null), 2);
        GameFilterOptions draft = new GameFilterOptions(o);
        draft.selected |= VARIATION;
        expect(draft.filter(SUBQUEST,names,text,quests,null));
        expect(o.filter(SUBQUEST,names,text,quests,null), 2);
    }
}
""",
                encoding="utf-8",
            )
            subprocess.run(["javac", "-encoding", "UTF-8", "-d", tmp, JAVA, runner], check=True)  # noqa: S603, S607
            subprocess.run(["java", "-cp", tmp, "org.veritr1x.bunker.Check"], check=True)  # noqa: S603, S607
