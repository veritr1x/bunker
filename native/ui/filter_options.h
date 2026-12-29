// The Unity dialog uses the same catalog and price bits as GameFilterOptions.
// Keep the matching code independent of IL2CPP so it can be exercised on a host.
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { int id, hero, series, weapon; } FilterTrait;
typedef struct { const char *key, *title, *extra, *costumes; } FilterTitle;
#include "filter_catalog.h"

#define FILTER_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
enum { QUEST_TAB, PREMIUM_TAB, EVENT_TAB, CHAPTER_TAB, SHOP_TAB, EXCHANGE_TAB };
enum { ORDER_GAME, ORDER_NAME, ORDER_DATE, ORDER_END };
enum { EXCHANGE_HIDDEN=4096 }; // Above type and refresh bits. See GameFilterOptions.

// One record per offer or quest. Groups OR within a range/reward choice,
// and intersect on the same record across different groups.
typedef struct FilterDetail {
    uint32_t flags;
    int64_t end;
    char *text;
    struct FilterDetail *next;
} FilterDetail;

typedef struct {
    char name[512], key[512];
    int id, tags;
    int64_t added, ending, run_start, first_start;
    int year, month, day, favorite;
    FilterDetail *details;
    const FilterTitle *info;
    const char *costumes;
} FilterRow;

typedef struct {
    int tags, weapon, hero, series, sort, reverse;
    uint32_t extra;
    int year, month, pinned, soon, this_run;
#ifdef __ANDROID__
    char query[512]; // The Android text field accepts longer searches.
#else
    char query[41];
#endif
} FilterChoice;

static inline int filter_parse_choice(const char *line,FilterChoice *out) {
    FilterChoice c={0};
    if (sscanf(line,"v1 %d %d %d %d %d %d %u %d %d %d %d %d",
               &c.tags,&c.weapon,&c.hero,&c.series,&c.sort,&c.reverse,&c.extra,
               &c.year,&c.month,&c.pinned,&c.soon,&c.this_run)<11 ||
        c.hero<0 || c.hero>FILTER_SIZE(filter_heroes) || c.series<0 || c.series>FILTER_SIZE(filter_series) ||
        c.sort<0 || c.sort>ORDER_END || c.month<0 || c.month>12) return 0;
    *out=c;
    return 1;
}

static inline int filter_load_choice(const char *path,FilterChoice *out,unsigned int *pins,int *count,int limit) {
    FILE *f=fopen(path,"rb");
    if (!f) return 0;
    FilterChoice c;
    char line[256];
    int ok=fgets(line,sizeof line,f) && filter_parse_choice(line,&c) && fgets(line,sizeof line,f);
    if (ok) {
        line[strcspn(line,"\r\n")]=0;
        snprintf(c.query,sizeof c.query,"%.40s",line);
        *out=c;
        *count=0;
        while (*count<limit && fscanf(f,"%u",&pins[*count])==1) ++*count;
    }
    fclose(f);
    return ok;
}

static void filter_calendar_day(FilterRow *row) {
    if (!row->added) return;
    time_t sec=(time_t)(row->added/1000);
    struct tm *parts=gmtime(&sec);
    if (parts) {row->year=1900+parts->tm_year; row->month=parts->tm_mon+1; row->day=parts->tm_mday;}
}

// Compact JSON written by the server. A missing or undated row sorts last.
static int64_t filter_start(const char *dates, int tab, int id, int first) {
    if (!dates || id <= 0) return 0;
    char key[32];
    const char *prefix = tab == QUEST_TAB ? "q" : tab == SHOP_TAB || tab == EXCHANGE_TAB ? "shop" : "s";
    int n = snprintf(key,sizeof key,"\"%s%s%d\":",first ? "first." : "",prefix,id);
    const char *hit = strstr(dates,key);
    return hit ? strtoll(hit+n,NULL,10) : 0;
}

static int64_t filter_date(const char *dates, int tab, int id) {
    return filter_start(dates,tab,id,0);
}

static void filter_row_dates(FilterRow *row,const char *dates,int tab) {
    row->run_start=filter_date(dates,tab,row->id);
    int64_t first=filter_start(dates,tab,row->id,1);
    row->first_start=first>0 && first<row->run_start ? first : row->run_start;
}

static const FilterTitle *filter_title(const char *key) {
    int lo = 0, hi = FILTER_SIZE(filter_titles);
    while (lo < hi) {
        int mid = lo + (hi-lo)/2;
        int cmp = strcmp(key, filter_titles[mid].key);
        if (!cmp) return filter_titles + mid;
        if (cmp < 0) hi = mid;
        else lo = mid + 1;
    }
    return NULL;
}

static const FilterTitle *filter_run_title(const char *key, int id) {
    if (strcmp(key,"confirm_weapon")) return filter_title(key);
    char run[40];
    snprintf(run,sizeof run,"confirm_weapon#%d",id);
    return filter_title(run);
}

static void filter_lower(char *text) {
    for (; *text; text++) *text = (char)tolower((unsigned char)*text);
}

static int filter_tags(int tab, const FilterRow *r, int live) {
    const char *key = r->key, *title = r->name;
    if (tab == SHOP_TAB || tab == EXCHANGE_TAB) return live;
    if (tab == CHAPTER_TAB) {
        if (!strcmp(key, "chapter_ex")) return 16;
        if (strncmp(key, "chapter_", 8)) return 0;
        int n = atoi(key + 8);
        if (n < 1 || n > 25) return 0;
        int number = n <= 12 ? n : (n - 13) % 6 + 1;
        int arc = n <= 12 ? 1 : n == 25 ? 8 : ((n <= 18) == (number <= 3)) ? 2 : 4;
        return arc | (1 << (number + 4));
    }
    if (tab == QUEST_TAB) {
        static const int types[] = {64,2,4,32,1,256,128,64,64,64,8,64,16};
        int bits = live >= 0 && live < FILTER_SIZE(types) ? types[live] : 64;
        if (r->id == 11 || (r->id <= 0 && bits == 64)) bits = 1;
        if (r->id == 11 || strstr(title,"once per day") || strstr(title,"once-per-day") || strstr(title,"1日1回")) bits |= 512;
        if (strstr(title,"crossover") || strstr(title,"コラボ")) bits |= 1024;
        if (strstr(title,"anniversary") || strstr(title,"周年")) bits |= 2048;
        return bits;
    }
    if (tab == EVENT_TAB) {
        int bits = strstr(title,"bronze") ? 128 : strstr(title,"silver") ? 256 : strstr(title,"gold") ? 512 : 64;
        if (strstr(title,"blazing") || !strncmp(key,"event_331_",10)) bits |= 1;
        if (strstr(title,"cascading")) bits |= 2;
        if (strstr(title,"tempestuous") || !strncmp(key,"event_313_",10)) bits |= 4;
        if (strstr(title,"aurora")) bits |= 8;
        if (strstr(title,"gloomy") || !strncmp(key,"event_315_",10)) bits |= 16;
        if (strstr(title,"crossover") || strstr(title,"parrah-noya") || strstr(title,"nelgel")) bits |= 32;
        const char *vol = strstr(title,"vol.");
        int n = vol ? atoi(vol+4) : 0;
        return bits | (n >= 1 && n <= 3 ? 1024 << (n-1) : 0);
    }
    if (!strncmp(key,"step_up_",8)) live |= 4;
    if (strstr(title,"crossover")) live |= 8;
    if (strstr(title,"festival")) live |= 16;
    if (strstr(title,"anniversary")) live |= 32;
    if (strstr(title,"guaranteed")) live |= 64;
    if (strstr(title,"elemental")) live |= 512;
    return live;
}

static inline void filter_describe_row(FilterRow *r,int tab,int type,const char *dates,const char *index) {
    filter_row_dates(r,dates,tab);
    r->info=tab>=PREMIUM_TAB && tab<=CHAPTER_TAB ? filter_run_title(r->key,r->id) : NULL;
    snprintf(r->name,sizeof r->name,"%s",r->info ? r->info->title : r->key);
    filter_lower(r->name);
    r->tags=filter_tags(tab,r,type);
    r->costumes=r->info ? r->info->costumes : NULL;
    if (tab==PREMIUM_TAB && index && strcmp(r->key,"bunker_all")) {
        char id[550];
        int len=snprintf(id,sizeof id,"\"%d:%s\":[",r->id,r->key);
        const char *hit=strstr(index,id);
        if (hit) r->costumes=hit+len;
    }
}

static int filter_costume(const FilterChoice *c, const char *ids) {
    if (!(c->hero || c->series || c->weapon)) return 1;
    while (ids && isdigit((unsigned char)*ids)) {
        char *end;
        long id = strtol(ids, &end, 10);
        for (int j=0; j<FILTER_SIZE(filter_traits); j++) {
            const FilterTrait *t = filter_traits+j;
            if (t->id != id) continue;
            if ((!c->hero || c->hero == t->hero+1) && (!c->series || c->series == t->series+1)
                && (!c->weapon || c->weapon & (1 << t->weapon))) return 1;
            break;
        }
        if (*end != ',') break;
        ids = end+1;
    }
    return 0;
}

static int filter_detail_matches(uint32_t want, uint32_t have) {
    const uint32_t required=want&0x80000fffu;
    if ((have&required)!=required) return 0;
    static const uint32_t any[]={127u<<12,15u<<19,15u<<23,15u<<27};
    for (int i=0;i<FILTER_SIZE(any);i++)
        if ((want&any[i]) && !(want&any[i]&have)) return 0;
    return 1;
}

static int filter_matches(const FilterChoice *c, int tab, FilterRow *row) {
    if (tab==EXCHANGE_TAB && (row->tags & EXCHANGE_HIDDEN)) return 0;
    // Sorting, month/year selection and Results must use the same UTC date.
    int64_t date=c->this_run ? row->run_start : row->first_start;
    if (date && row->added!=date) {
        row->added=date;
        filter_calendar_day(row);
    }
    if ((c->pinned && !row->favorite) || (c->year && c->year!=row->year) ||
        (c->month && c->month!=row->month)) return 0;
    static const int groups[][3] = {{511,3584,0},{387,68,568},{63,960,7168},{31,131040,0},
                                    {255,3840,0},{255,3840,0}};
    for (int j=0; j<3; j++) {
        int choice = c->tags & groups[tab][j];
        if (choice && !(row->tags & choice)) return 0;
    }
    if (tab == PREMIUM_TAB && !filter_costume(c,row->costumes)) return 0;
    char search[1600], query[sizeof c->query], *missing[sizeof c->query];
    int n=0;
    if (c->query[0]) {
        snprintf(search,sizeof search,"%s %s #%d %s",row->name,row->key,row->id,row->info ? row->info->extra : "");
        filter_lower(search);
        memcpy(query,c->query,sizeof query);
        filter_lower(query);
        for (char *word=query; word && *word;) {
            char *next = strchr(word,' ');
            if (next) *next++ = 0;
            if (!strstr(search,word)) missing[n++]=word;
            word = next;
        }
    }
    int matched=!n && !c->extra && !c->soon;
    row->ending=0;
    if (matched && c->sort!=ORDER_END) return 1;
    for (FilterDetail *it=row->details;it;it=it->next) {
        if (c->soon && (!it->end || it->end>7LL*86400000)) continue;
        if (!filter_detail_matches(c->extra,it->flags)) continue;
        int j=0;
        while (j<n && strstr(it->text,missing[j])) ++j;
        if (j!=n) continue;
        matched=1;
        if (it->end && (!row->ending || it->end<row->ending)) row->ending=it->end;
    }
    return matched;
}

static int filter_before(const FilterChoice *c, const FilterRow *a, const FilterRow *b) {
    if (a->favorite!=b->favorite) return a->favorite;
    if (c->sort == ORDER_NAME) return c->reverse ? strcmp(a->name,b->name)>=0 : strcmp(a->name,b->name)<0;
    if (c->sort == ORDER_GAME) return c->reverse;
    int64_t left=c->sort==ORDER_END ? a->ending : a->added;
    int64_t right=c->sort==ORDER_END ? b->ending : b->added;
    return left && (!right || (c->reverse ? left>right : left<right));
}

static inline int filter_indices(const FilterChoice *c, int tab, FilterRow *rows, int n, int *out) {
    int count = 0;
    for (int i=0; i<n; i++) {
        if (!filter_matches(c,tab,rows+i)) continue;
        int j=count++;
        while (j && filter_before(c, rows+i, rows+out[j-1])) {
            out[j]=out[j-1];
            --j;
        }
        out[j]=i;
    }
    return count;
}
