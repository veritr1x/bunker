"""Exercise the Unity filter independently of the player and the phone SDK."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from filter_catalog import generate

ROOT = Path(__file__).resolve().parents[2]
HAVE_CC = bool(shutil.which("cc"))


@pytest.mark.skipif(not HAVE_CC, reason="requires a C compiler")
class TestPortableFilter:
    def test_exchange_follows_applied_rows(self, tmp_path):
        generate(ROOT / "android/summon-search.json", tmp_path / "filter_catalog.h")
        (tmp_path / "test.c").write_text(
            r"""
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
enum { FILTER_MAX=32, FILTER_SUMMONS=1, FILTER_QUESTS=2, FILTER_EXCHANGE=4 };
static uint8_t filter_hidden_exchange[FILTER_MAX];
static struct { int generation; } search_ui={3};
static const char select_label_path[]="./labels";
typedef struct { int id,label; } Row;
static void *array_item(void *items,int i) { return (Row *)items+i; }
static int filter_number(void *item,const char *field) {
    return strstr(field,"Label") ? ((Row *)item)->label : ((Row *)item)->id;
}
static int filter_summon_id(void *item) { return ((Row *)item)->id; }
static void filter_row_data(int kind,void *item,int *id,int *type) {
    *id=((Row *)item)->id; *type=kind;
}
#include "filter_request.h"

static const char *snapshot="";
static void save(const char *filename,const char *contents) {
    FILE *f=fopen(filename,"wb");
    assert(f);
    fputs(contents,f);
    fclose(f);
}

static void exchange(int count) {
    Row shops[6]={{8156},{8158},{6008},{6064},{7001},{8010}};
    filter_io_reset(FILTER_EXCHANGE,1);
    filter_query(FILTER_EXCHANGE,shops,count,-3,2);
    FILE *f=fopen("filter-rows.tsv","wb");
    assert(f);
    fputs("2003\t1\t100\n",f);
    fputs(snapshot,f);
    fputs("-1\t0\t1\t480\n-1\t0\t1\t481\n"  // shared medal
          "-1\t1\t1\t559001\n"
          "-1\t2\t2\t510\n-1\t3\t2\t10000510\n" // different Record runs
          "-1\t5\t1\t99\n-1\t5\t1\t480\n"      // unseen source wins
          "0\t3\t0\toffer\n",f);
    fclose(f);
    assert(filter_reply(3,FILTER_EXCHANGE,count)==-3);
}

int main(void) {
    fclose(fopen("filter-ready","wb"));
    // Start with choices written by the existing dialogs, no in-memory rows.
    save("filter-choice-1.txt","v1 128 0 0 0 0 0 1 0 0 0 0 0\nmedal\n");
    save("filter-choice-0.txt","v1 2 0 0 0 0 0 0 0 0 1 0 0\n\n510\n");
    snapshot="-2\t1\t480\t128\tone\n-3\t1\t0\tmedal\n"
             "-2\t1\t481\t2\ttwo\n-3\t1\t0\tmedal\n"
             "-2\t1\t559001\t128\tthree\n-3\t1\t0\tbook\n-3\t0\t0\tmedal\n"
             "-2\t2\t510\t1\tRecord\n-2\t2\t10000510\t1\tRecord\n-4\t0\t0\t\n";
    exchange(6);
    assert(filter_io.sources==(7<<16));
    assert(!memcmp(filter_hidden_exchange,(uint8_t[]){0,1,0,1,0,0},6));
    // No matching Premium banner this week. The saved quest choice still applies.
    save("filter-choice-1.txt","v1 1 0 0 0 0 0 0 0 0 0 0\n\n");
    exchange(6);
    assert(filter_io.sources==(3<<16));
    assert(!memcmp(filter_hidden_exchange,(uint8_t[]){0,0,0,1,0,0},6));
    // A saved date choice follows the current run, and localised names
    // still provide the campaign tags when no source dialog was opened.
    save("filter-dates.json","{\"q510\":1672531200000,\"first.q510\":1609459200000,\"q10000510\":1672531200000}");
    save("filter-choice-0.txt","v1 1024 0 0 0 0 0 0 2023 1 0 0 1\n\n");
    snapshot="-2\t2\t510\t1\tコラボ\n-2\t2\t10000510\t1\tRecord\n-4\t0\t0\t\n";
    exchange(6);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[]){0,0,0,1,0,0},6));
    snapshot="-2\t2\t510\t1\tCrossover\n-2\t2\t10000510\t1\tRecord\n"; // incomplete
    exchange(6);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[6]){0},6));
    snapshot=""; // older server, no replay records
    exchange(6);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[6]){0},6));
    save("filter-choice-1.txt","v1 0 0 0 0 1 1 0 0 0 0 0 0\n\n480\n");
    save("filter-choice-0.txt","bad data");
    exchange(6);
    assert(!filter_io.sources); // only sorted or pinned, no active criteria
    Row summons[]={{480,1},{481,1},{559001,1},{481,1}}, quests[]={{510,0},{10000510,0}};
    filter_remember_sources(FILTER_SUMMONS,summons,4,(uint8_t[]){0,0,0,1});
    filter_remember_sources(FILTER_QUESTS,quests,2,(uint8_t[]){1,0});
    filter_remember_sources(FILTER_SUMMONS,(Row[]){{480,2}},1,(uint8_t[]){1});
    save("filter-choice-1.txt","v1 1 0 0 0 0 0 0 0 0 0 0\n\n");
    exchange(6);
    assert(!filter_io.sources);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[]){0,1,0,1,0,0},6));
    filter_remember_sources(FILTER_SUMMONS,summons,4,(uint8_t[]){0,0,1,0});
    exchange(6);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[]){1,0,0,1,0,0},6));
    exchange(1);
    assert(!filter_hidden_exchange[0]); // never hide every tab
    filter_remember_sources(FILTER_QUESTS,quests,2,(uint8_t[]){1,1});
    filter_query(FILTER_SUMMONS,summons,4,-3,4); // new list, no restored matches
    exchange(6);
    assert(!memcmp(filter_hidden_exchange,(uint8_t[6]){0},6));
    return 0;
}
""",
            encoding="utf-8",
        )
        subprocess.run(  # noqa: S603
            ["cc", "-std=c11", "-Wall", "-Werror", "-I.", "-I", ROOT / "native/ui", "test.c", "-o", "test"],  # noqa: S607
            cwd=tmp_path,
            check=True,
        )
        subprocess.run([str(tmp_path / "test")], cwd=tmp_path, check=True)  # noqa: S603

    def test_shared_catalog_and_matching(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            generate(ROOT / "android/summon-search.json", root / "filter_catalog.h")
            shutil.copyfile(ROOT / "native/ui/filter_options.h", root / "filter_options.h")
            shutil.copyfile(ROOT / "native/ui/filter_saved.h", root / "filter_saved.h")
            (root / "test.c").write_text(
                r"""
#include <assert.h>
#define BUNKER_FILTER_UNITY
#include "filter_options.h"

enum { FILTER_MAX=2048 };
static struct { char dir[4096]; int64_t token; } filter_io={".",123};
static struct {
    int tab, total, live, calendar;
    FilterRow *rows;
    FilterDetail *details;
    char *detail_data;
    FilterChoice applied, draft;
} panel;
static char *filter_read_index(const char *path) {
    assert(!strcmp(path,"./filter-rows.tsv"));
    const char raw[]="123\t1\t200\n-1\t1\t1\t480\n0\t2147483648\t400\tbook\n0\t2\t0\trare medal\n";
    return memcpy(malloc(sizeof raw),raw,sizeof raw);
}
#include "filter_saved.h"

static void preferences_and_snapshot(void) {
    panel.rows=calloc(2,sizeof *panel.rows);
    panel.total=2;
    panel.tab=SHOP_TAB;
    panel.rows[0].id=123;
    panel.rows[1].id=456;
    filter_preferences(1);
    filter_pin(panel.rows);
    panel.applied=(FilterChoice){.year=2023,.query="pack",.extra=0x80000000u,.this_run=1};
    filter_save_preferences();
    // The same ID cannot leak a favorite into a different screen.
    panel.rows[0].favorite=0;
    panel.tab=EXCHANGE_TAB;
    filter_preferences(1);
    assert(!panel.rows[0].favorite && !panel.draft.year);
    // A calendar window where the favorite is unavailable keeps the pin.
    panel.tab=SHOP_TAB;
    panel.rows[0].id=777;
    filter_preferences(1);
    assert(!panel.rows[0].favorite && panel.draft.year==2023 && panel.draft.this_run);
    assert(!strcmp(panel.draft.query,"pack") && panel.draft.extra==0x80000000u);
    filter_save_preferences();
    panel.rows[1].id=123;
    filter_preferences(1);
    assert(panel.rows[1].favorite && !panel.rows[0].favorite);
    filter_pin(panel.rows+1);
    filter_save_preferences();
    filter_preferences(1);
    assert(!panel.rows[1].favorite);
    filter_io.token=122;
    filter_read_details();
    assert(!panel.live);
    filter_free_rows();
    panel.rows=calloc(2,sizeof *panel.rows);
    filter_io.token=123;
    filter_read_details();
    FilterDetail *first=panel.rows[0].details;
    assert(panel.live && panel.calendar && first && !panel.rows[1].details);
    assert(!first->end && first->flags==2 && !strcmp(first->text,"rare medal"));
    assert(first->next->end==200 && first->next->flags==0x80000000u);
    filter_free_rows();
}

static void summon_heart(void) {
    int out[3];
    panel.rows=calloc(3,sizeof *panel.rows);
    panel.tab=PREMIUM_TAB;
    panel.total=3;
    panel.rows[0].id=10;
    panel.rows[1].id=42;
    panel.rows[2].id=59;
    filter_preferences(0);
    panel.applied=(FilterChoice){.query="festival",.extra=1,.reverse=1};
    filter_save_preferences();
    panel.applied=(FilterChoice){0};  // a calendar where the saved search has no matches
    assert(filter_banner_favorite(EVENT_TAB,42,1)==-1);
    assert(filter_banner_favorite(PREMIUM_TAB,999,1)==-1);
    assert(filter_banner_favorite(PREMIUM_TAB,59,1)==1);
    assert(filter_indices(&panel.applied,PREMIUM_TAB,panel.rows,3,out)==3);
    assert(out[0]==2 && out[1]==0 && out[2]==1);
    assert(filter_banner_favorite(PREMIUM_TAB,42,1)==1);
    assert(filter_indices(&panel.applied,PREMIUM_TAB,panel.rows,3,out)==3);
    assert(out[0]==1 && out[1]==2 && out[2]==0);
    assert(panel.rows[0].id==10 && panel.rows[2].id==59);
    filter_pin(panel.rows);  // cancel a draft in Results
    filter_preferences(0);
    assert(filter_banner_favorite(PREMIUM_TAB,10,0)==0);
    FilterChoice favorites={.pinned=1};
    assert(filter_indices(&favorites,PREMIUM_TAB,panel.rows,3,out)==2 && out[0]==1 && out[1]==2);
    assert(filter_banner_favorite(PREMIUM_TAB,42,1)==0);
    filter_preferences(1);
    assert(panel.draft.reverse && panel.draft.extra==1 && !strcmp(panel.draft.query,"festival"));
    assert(filter_indices(&favorites,PREMIUM_TAB,panel.rows,3,out)==1 && out[0]==2);
    // Unpin the only visible favorite. Keep the other active sort criteria.
    panel.applied=(FilterChoice){.pinned=1,.reverse=1};
    filter_save_preferences();
    assert(filter_banner_favorite(PREMIUM_TAB,59,1)==0);
    assert(!panel.applied.pinned && panel.applied.reverse);
    assert(filter_indices(&panel.applied,PREMIUM_TAB,panel.rows,3,out)==3);
    assert(out[0]==2 && out[1]==1 && out[2]==0);
    filter_preferences(1);
    assert(!panel.draft.pinned && panel.draft.reverse);
    panel.rows[1].id=59; // Multiple steps use a single pin.
    assert(filter_banner_favorite(PREMIUM_TAB,59,1)==1);
    assert(panel.rows[1].favorite && panel.rows[2].favorite);
    assert(filter_banner_favorite(PREMIUM_TAB,59,1)==0);
    assert(!panel.rows[1].favorite && !panel.rows[2].favorite);
    filter_free_rows();
}

int main(void) {
    preferences_and_snapshot();
    summon_heart();
    assert(FILTER_SIZE(filter_skin)==SKIN_COUNT);
    assert(FILTER_SIZE(filter_portraits)==FILTER_SIZE(filter_heroes));
    for (int i=0;i<FILTER_SIZE(filter_heroes);i++) {
        assert(filter_portraits[i]>0);
        if (!strcmp(filter_heroes[i],"2P")) assert(filter_portraits[i]==100001);
        if (!strcmp(filter_heroes[i],"Emil")) assert(filter_portraits[i]==1017);
    }
    for (int s=0;s<SKIN_COUNT;s++) {
        assert(filter_skin[s].size>32);
        assert(memcmp(filter_skin[s].png,"\x89PNG\r\n\x1a\n",8)==0);
    }
    const FilterTitle *all = filter_title("bunker_all");
    assert(all && !filter_title("no_such_banner"));
    assert(filter_run_title("bunker_all",1)==all);
    const FilterTitle *happy = filter_run_title("confirm_weapon",970010);
    const FilterTitle *sunMoon = filter_run_title("confirm_weapon",970011);
    assert(happy && strstr(happy->title,"Happy Home") && strstr(happy->extra,"1201"));
    assert(sunMoon && strstr(sunMoon->title,"The Sun and the Moon") && strstr(sunMoon->extra,"1202"));
    int n = 1;
    for (const char *p = all->costumes; *p; ++p) n += *p == ',';
    assert(n == 280 && FILTER_SIZE(filter_traits) == n);
    for (int i = 0; i < n; ++i) {
        const FilterTrait *t = filter_traits+i;
        FilterChoice pick = {.hero=t->hero+1, .series=t->series+1, .weapon=1<<t->weapon};
        assert(filter_costume(&pick, all->costumes));
    }
    // Rion and Gayle cannot jointly satisfy a filter for Rion with a short sword.
    FilterChoice c = {.hero=filter_traits[0].hero+1, .weapon=1<<1};
    assert(!filter_costume(&c, "10100,10101"));
    c.weapon = 1<<5;
    assert(filter_costume(&c, "10100,10101"));
    FilterRow rows[] = {{.key="step_up_1",.name="festival",.id=44}, {.name="anniversary"}};
    rows[0].tags = filter_tags(PREMIUM_TAB, rows, 1);
    rows[1].tags = filter_tags(PREMIUM_TAB, rows+1, 2);
    int out[4];
    c = (FilterChoice){.tags=1|4|16, .query="fest #44"};
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==1 && out[0]==0);
    strcpy(c.query, "Fest #44");
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==1 && out[0]==0);
    c.tags = 2|4|16;
    assert(!filter_indices(&c, PREMIUM_TAB, rows, 2, out));
    c = (FilterChoice){.sort=ORDER_NAME};
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==2 && out[0]==1);
    c.reverse = 1;
    assert(filter_indices(&c, PREMIUM_TAB, rows, 2, out)==2 && out[0]==0);
    FilterRow chapter = {.key="chapter_13"}, event = {.name="blazing gold vol. 2"};
    FilterRow quest = {.id=11};
    assert(filter_tags(CHAPTER_TAB, &chapter, 0)==(2|32));
    assert(filter_tags(EVENT_TAB, &event, 0)==(1|512|2048));
    assert(filter_tags(QUEST_TAB, &quest, 0)==(1|512));
    FilterRow groups[] = {{.tags=128|4|8}, {.tags=2|4|8}, {.tags=2|4|32}, {.tags=1|64|8}};
    c=(FilterChoice){.tags=128|2|4|8};
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==2 && out[0]==0 && out[1]==1);
    c.tags &= ~387; // All costs keeps the format and campaign constraints.
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==2);
    c=(FilterChoice){0};
    assert(filter_indices(&c,PREMIUM_TAB,groups,4,out)==4);
    FilterRow shops[] = {{.name="monthly item pack",.tags=2|2048,.id=91},
                         {.name="gems",.tags=1|256,.id=92},
                         {.name="limited-time pack",.tags=2|256,.id=93},
                         {.name="pack",.tags=2|2048,.id=94}};
    c=(FilterChoice){.tags=2|1|2048,.query="pack 94"};
    assert(filter_indices(&c,SHOP_TAB,shops,4,out)==1 && out[0]==3);
    c=(FilterChoice){.tags=2|256};
    assert(filter_indices(&c,EXCHANGE_TAB,shops,4,out)==1 && out[0]==2);
    const char *dates="{\"q12\":1710000000000,\"s12\":1640000000000,\"s123\":1680000000000,\"shop12\":1670000000000}";
    assert(filter_date(dates,QUEST_TAB,12)==1710000000000LL);
    assert(filter_date(dates,EVENT_TAB,12)==1640000000000LL);
    assert(filter_date(dates,SHOP_TAB,12)==1670000000000LL);
    assert(filter_date(dates,EXCHANGE_TAB,12)==1670000000000LL);
    assert(!filter_date(dates,SHOP_TAB,123));
    assert(!filter_date(dates,PREMIUM_TAB,1) && !filter_date(NULL,CHAPTER_TAB,12));
    const char *editions="{\"first.q506\":1633658400000,\"q506\":1655085600000,\"q512\":1640000000000}";
    FilterRow archived[]={{.id=506},{.id=512}};
    for (int i=0;i<2;i++) filter_row_dates(archived+i,editions,QUEST_TAB);
    c=(FilterChoice){.sort=ORDER_DATE};
    assert(filter_indices(&c,QUEST_TAB,archived,2,out)==2 && out[0]==0);
    assert(archived[0].year==2021 && archived[0].month==10 && archived[0].day==8);
    c.this_run=1;
    assert(filter_indices(&c,QUEST_TAB,archived,2,out)==2 && out[0]==1);
    assert(archived[0].year==2022 && archived[0].month==6 && archived[0].day==13);
    c.year=2022; c.month=6;
    assert(filter_indices(&c,QUEST_TAB,archived,2,out)==1 && out[0]==0);
    c.this_run=0;
    assert(filter_indices(&c,QUEST_TAB,archived,2,out)==0);
    assert(archived[1].first_start==archived[1].run_start);
    FilterRow runs[]={{.added=1700000000000LL,.tags=2},{.tags=2},
                      {.added=1600000000000LL,.tags=4},{.added=1700000000000LL,.tags=2}};
    c=(FilterChoice){.sort=ORDER_DATE};
    assert(filter_indices(&c,QUEST_TAB,runs,4,out)==4);
    assert(out[0]==2 && out[1]==0 && out[2]==3 && out[3]==1);
    c.reverse=1;
    assert(filter_indices(&c,PREMIUM_TAB,runs,4,out)==4);
    assert(out[0]==0 && out[1]==3 && out[2]==2 && out[3]==1);
    c.tags=2;
    assert(filter_indices(&c,QUEST_TAB,runs,4,out)==3 && out[0]==0 && out[1]==3 && out[2]==1);
    assert(filter_indices(&c,SHOP_TAB,runs,4,out)==3 && out[0]==0 && out[1]==3 && out[2]==1);
    c.reverse=0;
    c.tags=2|4;
    assert(filter_indices(&c,EXCHANGE_TAB,runs,4,out)==4 && out[0]==2 && out[1]==0 && out[2]==3 && out[3]==1);
    for (int i=0;i<4;i++) filter_calendar_day(runs+i);
    c=(FilterChoice){.year=2023,.month=11};
    assert(filter_indices(&c,QUEST_TAB,runs,4,out)==2 && out[0]==0 && out[1]==3);
    FilterDetail sold={1,600,"black pearl",NULL}, stock={2,0,"book",&sold}, both={3,100,"black pearl",NULL};
    runs[0].details=&stock;
    runs[1].details=&both;
    c=(FilterChoice){.extra=3,.query="Pearl"};
    assert(filter_indices(&c,EXCHANGE_TAB,runs,4,out)==1 && out[0]==1);
    runs[1].tags|=EXCHANGE_HIDDEN;
    assert(filter_indices(&c,EXCHANGE_TAB,runs,4,out)==0);
    assert(filter_indices(&(FilterChoice){0},EXCHANGE_TAB,runs,4,out)==3 && out[1]==2);
    runs[1].tags&=~EXCHANGE_HIDDEN;
    c=(FilterChoice){.sort=ORDER_END,.soon=1};
    assert(filter_indices(&c,SHOP_TAB,runs,4,out)==2 && out[0]==1 && out[1]==0);
    runs[3].favorite=1;
    c=(FilterChoice){.sort=ORDER_DATE};
    assert(filter_indices(&c,QUEST_TAB,runs,4,out)==4 && out[0]==3);
    c.pinned=1;
    assert(filter_indices(&c,QUEST_TAB,runs,4,out)==1 && out[0]==3);
    assert(filter_detail_matches((3u<<19)|(1u<<27),(2u<<19)|(1u<<27)));
    assert(!filter_detail_matches((3u<<19)|(1u<<27),(2u<<19)|(2u<<27)));
    return 0;
}
""",
                encoding="utf-8",
            )
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "test.c", "-o", "test"], cwd=root, check=True)  # noqa: S607
            subprocess.run([str(root / "test")], cwd=root, check=True)  # noqa: S603
