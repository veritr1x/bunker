// The Unity dialog uses the same catalog and price bits as GameFilterOptions.
// Keep the matching code independent of IL2CPP so it can be exercised on a host.
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { int id, hero, series, stars, weapon; } FilterTrait;
typedef struct { const char *key, *title, *extra, *costumes; } FilterTitle;
#include "filter_catalog.h"

#define FILTER_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
enum { QUEST_TAB, PREMIUM_TAB, EVENT_TAB, CHAPTER_TAB };

typedef struct {
    char name[512], key[512];
    int id, tags;
    const FilterTitle *info;
    const char *costumes;
} FilterRow;

typedef struct {
    int tags, rarity, weapon, hero, series, alpha, reverse;
    char query[41];
} FilterChoice;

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

static void filter_lower(char *text) {
    for (; *text; text++) *text = (char)tolower((unsigned char)*text);
}

static int filter_tags(int tab, const FilterRow *r, int live) {
    const char *key = r->key, *title = r->name;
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

static int filter_costume(const FilterChoice *c, const char *ids) {
    if (!(c->hero || c->series || c->rarity || c->weapon)) return 1;
    while (ids && isdigit((unsigned char)*ids)) {
        char *end;
        long id = strtol(ids, &end, 10);
        for (int j=0; j<FILTER_SIZE(filter_traits); j++) {
            const FilterTrait *t = filter_traits+j;
            if (t->id != id) continue;
            if ((!c->hero || c->hero == t->hero+1) && (!c->series || c->series == t->series+1)
                && (!c->rarity || c->rarity & (1 << t->stars))
                && (!c->weapon || c->weapon & (1 << t->weapon))) return 1;
            break;
        }
        if (*end != ',') break;
        ids = end+1;
    }
    return 0;
}

static int filter_matches(const FilterChoice *c, int tab, const FilterRow *row) {
    static const int groups[][3] = {{511,3584,0},{387,68,568},{63,960,7168},{31,131040,0}};
    for (int j=0; j<3; j++) {
        int choice = c->tags & groups[tab][j];
        if (choice && !(row->tags & choice)) return 0;
    }
    if (tab == PREMIUM_TAB && !filter_costume(c,row->costumes)) return 0;
    if (!c->query[0]) return 1;
    char search[1600], query[sizeof c->query];
    snprintf(search,sizeof search,"%s %s #%d %s",row->name,row->key,row->id,row->info ? row->info->extra : "");
    filter_lower(search);
    memcpy(query,c->query,sizeof query);
    for (char *word=query; word && *word;) {
        char *next = strchr(word,' ');
        if (next) *next++ = 0;
        if (!strstr(search,word)) return 0;
        word = next;
    }
    return 1;
}

static int filter_indices(const FilterChoice *c, int tab, FilterRow *rows, int n, int *out) {
    int count = 0;
    for (int i=0; i<n; i++) {
        if (!filter_matches(c,tab,rows+i)) continue;
        int j=count++;
        while (j && c->alpha && strcmp(rows[out[j-1]].name, rows[i].name)>0) {
            out[j]=out[j-1];
            --j;
        }
        out[j]=i;
    }
    if (c->reverse) for (int i=0; i<count/2; i++) {
        int tmp=out[i]; out[i]=out[count-1-i]; out[count-1-i]=tmp;
    }
    return count;
}
