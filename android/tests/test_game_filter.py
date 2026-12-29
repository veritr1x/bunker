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
    static void check(boolean value) {
        if (!value) throw new AssertionError();
    }

    static void expect(int[] actual, int... expected) {
        if (!Arrays.equals(actual, expected)) throw new AssertionError(Arrays.toString(actual));
    }

    public static void main(String[] args) {
        GameFilterOptions source = new GameFilterOptions();
        source.selected=GEMS;
        source.extra=1<<31;
        source.pinned=true;
        source.character="Gayle";
        source.query="sword";
        check(source.sourceSettings(java.util.Collections.singleton("480")).equals(
                "v1 128 0 0 0 0 0 2147483648 0 0 1 0 0\\nGayle\\n\\nsword\\n480"));
        GameFilterOptions o = new GameFilterOptions();
        String[] names = {"festival", "crossover", "crossover", "festival"};
        String[] text = {"festival #139 gayle", "monthly 2b", "2b #56", "festival gayle"};
        int[] offers = {summonTags("limited_139", names[0], FREE | TICKETS),
            summonTags("step_up_21", names[1], PAID), summonTags("limited_56",names[2], GEMS),
            summonTags("limited_140", names[3], TICKETS)};
        expect(o.filter(PREMIUM,names,text,offers,null,null), 0,1,2,3);
        o.selected = FREE | PAID | GEMS;
        o.sort = NAME_ORDER;
        expect(o.filter(PREMIUM,names,text,offers,null,null), 1,2,0);
        o.descending = true;
        expect(o.filter(PREMIUM,names,text,offers,null,null),0,2,1);
        GameFilterOptions reversed = new GameFilterOptions(o);
        reversed.sort = GAME_ORDER;
        expect(reversed.filter(PREMIUM,names,text,offers,null,null),2,1,0);
        reversed.reset();
        if (reversed.active()) throw new AssertionError();
        o.descending = false;
        o.selected |= CROSSOVER | STEPS;
        expect(o.filter(PREMIUM,names,text,offers,null,null), 1);
        o.query = " 2B  MONTHLY ";
        expect(o.filter(PREMIUM,names,text,offers,null,null), 1);
        o.query = "Gayle";
        expect(o.filter(PREMIUM,names,text,offers,null,null));
        o.selected = FREE;
        expect(o.filter(PREMIUM,names,text,offers,null,null), 0);
        offers[0] = summonTags("limited_139", names[0], TICKETS);
        expect(o.filter(PREMIUM,names,text,offers,null,null));

        o = new GameFilterOptions();
        Costume hunter = new Costume("Gayle","Abstract",1);
        Costume android = new Costume("2B","Shattered",1);
        Costume oddity = new Costume("Emil","Puzzling",5);
        Costume[][] rows = {{hunter,android,oddity},{hunter,oddity},{android},null};
        o.character = "Gayle";
        o.series = "Shattered";
        expect(o.filter(PREMIUM,names,text,offers,rows,null));
        o.series = "";
        expect(o.filter(PREMIUM,names,text,offers,rows,null),0,1);
        o.weapons = 1 << 5;
        expect(o.filter(PREMIUM,names,text,offers,rows,null));
        o.character = "";
        o.weapons |= 1 << 1;
        o.series = "Shattered";
        expect(o.filter(PREMIUM,names,text,offers,rows,null),0,2);
        o.selected = GEMS;
        GameFilterOptions saved = new GameFilterOptions(o);
        o.reset();
        if (o.active()) throw new AssertionError();
        expect(o.filter(PREMIUM,names,text,offers,rows,null),0,1,2,3);
        expect(saved.filter(PREMIUM,names,text,offers,rows,null),2);
        boolean[] hearts={false,false,true,false};
        expect(o.filter(PREMIUM,names,text,offers,rows,null,null,hearts,null),2,0,1,3);
        hearts[1]=true;
        expect(o.filter(PREMIUM,names,text,offers,rows,null,null,hearts,null),1,2,0,3);
        o.pinned=true;
        expect(o.filter(PREMIUM,names,text,offers,rows,null,null,hearts,null),1,2);
        o.reset();

        int[] chapters = {chapterTags("chapter_1"), chapterTags("chapter_13"),
            chapterTags("chapter_19"), chapterTags("chapter_ex")};
        o.selected = SUN | MOON | chapterBit(1);
        expect(o.filter(CHAPTER,names,text,chapters,null,null),1,2);
        o.selected = MOON | chapterBit(1);
        expect(o.filter(CHAPTER,names,text,chapters,null,null),2);
        o.selected = MEMORIES;
        expect(o.filter(CHAPTER,names,text,chapters,null,null),3);
        if (chapterTags("chapter_12") != (GIRL | chapterBit(12)) ||
            chapterTags("chapter_16") != (MOON | chapterBit(4)) ||
            chapterTags("chapter_24") != (SUN | chapterBit(6)) ||
            chapterTags("chapter_47") != 0) throw new AssertionError();

        int[] events = {eventTags("event_315_11","g. a. aberration summon:silver lv.1"),
            eventTags("event_319_21","gold puppets parrah-noya summons vol. 2 lv.1"),
            eventTags("event_334_01","nelgel the netherfiend summons vol.2 lv.1"),
            eventTags("event_331_01","b. resentful witch summons: bronze lv.1")};
        o.selected = GLOOMY | SILVER;
        expect(o.filter(EVENT_SUMMON,names,text,events,null,null),0);
        o.selected = COLLAB_EVENT | VOL2;
        expect(o.filter(EVENT_SUMMON,names,text,events,null,null),1,2);
        o.selected |= STANDARD;
        expect(o.filter(EVENT_SUMMON,names,text,events,null,null),2);
        o.selected = BLAZING | BRONZE;
        expect(o.filter(EVENT_SUMMON,names,text,events,null,null),3);
        o.reset();
        expect(o.filter(EVENT_SUMMON,names,text,events,null,null),0,1,2,3);

        int[] quests = {questTags(1,501,"record"), questTags(2,300,"variation"),
            questTags(9,400011,"japanese 1st anniversary  once per day quest"), questTags(10,0,"")};
        o.selected = RECORD | TOWER;
        expect(o.filter(SUBQUEST,names,text,quests,null,null), 0,3);
        o.selected = ONCE | COLLAB;
        expect(o.filter(SUBQUEST,names,text,quests,null,null), 2);
        GameFilterOptions draft = new GameFilterOptions(o);
        draft.selected |= VARIATION;
        expect(draft.filter(SUBQUEST,names,text,quests,null,null));
        expect(o.filter(SUBQUEST,names,text,quests,null,null), 2);
        o.reset();
        int[] shops = {2|2048, 1|256, 2|256, 2|2048};
        o.selected = 2|1|2048;
        o.query = "gayle 139";
        expect(o.filter(SHOP,names,text,shops,null,null),0);
        o.query = "";
        o.selected = 2|256;
        expect(o.filter(EXCHANGE,names,text,shops,null,null),2);
        o.reset();
        long[] dates = {1700000000000L,0,1600000000000L,1700000000000L};
        o.sort = DATE_ORDER;
        expect(o.filter(SUBQUEST,names,text,quests,null,dates),2,0,3,1);
        o.descending = true;
        expect(o.filter(PREMIUM,names,text,offers,null,dates),0,3,2,1);
        o.selected = 2;
        expect(o.filter(SHOP,names,text,shops,null,dates),0,3,2);
        o.descending = false;
        expect(o.filter(EXCHANGE,names,text,shops,null,dates),2,0,3);
        o.descending = true;
        o.selected = RECORD | TOWER | VARIATION;
        expect(o.filter(SUBQUEST,names,text,quests,null,dates),0,3,1);
        GameFilterOptions dated = new GameFilterOptions(o);
        o.reset();
        if (o.active()) throw new AssertionError();
        expect(dated.filter(SUBQUEST,names,text,quests,null,dates),0,3,1);
        Detail sold=new Detail(1,600,"black pearl",null);
        Detail[] details={new Detail(2,0,"book",sold),new Detail(3,100,"black pearl",null),null,null};
        boolean[] pins={false,false,false,true};
        int[] months={202311,0,202009,202311};
        o.extra=3;
        o.query="pearl";
        expect(o.filter(EXCHANGE,names,text,shops,null,dates,details,pins,months),1);
        shops[1]|=EXCHANGE_HIDDEN;
        expect(o.filter(EXCHANGE,names,text,shops,null,dates,details,pins,months));
        o.reset();
        expect(o.filter(EXCHANGE,names,text,shops,null,dates),0,2,3);
        shops[1]&=~EXCHANGE_HIDDEN;
        o.reset();
        o.soon=true;
        o.sort=END_ORDER;
        expect(o.filter(SHOP,names,text,shops,null,dates,details,pins,months),1,0);
        o.reset();
        o.year=2023;
        o.month=11;
        expect(o.filter(SUBQUEST,names,text,quests,null,dates,details,pins,months),3,0);
        o.pinned=true;
        expect(o.filter(SUBQUEST,names,text,quests,null,dates,details,pins,months),3);
        o.reset();
        long rerun=1655085600000L, first=1633658400000L;
        check(o.selectedDate(rerun,first)==first);
        check(o.selectedDate(rerun,0)==rerun && o.selectedDate(first,rerun)==first);
        o.thisRun=true;
        check(new GameFilterOptions(o).selectedDate(rerun,first)==rerun);
        o.reset();
        check(o.selectedDate(rerun,first)==first);
    }
}
""",
                encoding="utf-8",
            )
            subprocess.run(["javac", "-encoding", "UTF-8", "-d", tmp, JAVA, runner], check=True)  # noqa: S603, S607
            subprocess.run(["java", "-cp", tmp, "org.veritr1x.bunker.Check"], check=True)  # noqa: S603, S607
