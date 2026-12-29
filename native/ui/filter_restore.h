// Exchange may be the first page after launch. Ask for the active rows
// needed by saved choices, never write a second copy of the user's filters.
// Bits 16..19 of the first shop category match bunker_filter_lists.go.
enum { RESTORE_PREMIUM=1<<16, RESTORE_QUESTS=1<<17, RESTORE_DETAILS=4 };

#ifdef __ANDROID__
static int filter_saved_name(const char **next,const char *const names[],int size) {
    const char *start=*next, *end=strchr(start,'\n');
    if (!end) return -1;
    *next=end+1;
    if (start==end) return 0;
    size_t len=(size_t)(end-start);
    for (int i=0;i<size;i++) if (strlen(names[i])==len && !memcmp(start,names[i],len)) return i+1;
    return -1;
}

static int filter_android_choice(FilterSources *s,const char *raw) {
    FilterChoice *c=&s->choice;
    const char *next=strchr(raw,'\n');
    if (!next || !filter_parse_choice(raw,c)) return 0;
    next++;
    c->hero=filter_saved_name(&next,filter_heroes,FILTER_SIZE(filter_heroes));
    c->series=filter_saved_name(&next,filter_series,FILTER_SIZE(filter_series));
    const char *end=strchr(next,'\n');
    if (c->hero<0 || c->series<0 || !end || (size_t)(end-next)>=sizeof c->query) return 0;
    memcpy(c->query,next,(size_t)(end-next));
    next=end+1;
    s->pin_count=0;
    while (*next && s->pin_count<FILTER_MAX) {
        char *after;
        unsigned long id=strtoul(next,&after,10);
        if (after==next) break;
        s->pins[s->pin_count++]=(unsigned int)id;
        next=after;
    }
    return 1;
}

static int filter_source_choice(FilterSources *s,int tab) {
    jclass cls=NULL;
    JNIEnv *env=bunker_filter_env(&cls);
    if (!env || !cls) return 0;
    jmethodID read=(*env)->GetStaticMethodID(env,cls,"sourceFilter","(I)Ljava/lang/String;");
    jstring value=read ? (*env)->CallStaticObjectMethod(env,cls,read,tab) : NULL;
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); return 0; }
    if (!value) return 0;
    const char *raw=(*env)->GetStringUTFChars(env,value,NULL);
    int ok=raw && filter_android_choice(s,raw);
    if (raw) (*env)->ReleaseStringUTFChars(env,value,raw);
    else (*env)->ExceptionClear(env);
    (*env)->DeleteLocalRef(env,value);
    return ok;
}
#else
static int filter_source_choice(FilterSources *s,int tab) {
    char path[4160];
    snprintf(path,sizeof path,"%s/filter-choice-%d.txt",filter_io.dir,tab);
    return filter_load_choice(path,&s->choice,s->pins,&s->pin_count,FILTER_MAX);
}
#endif

static int filter_request_source(FilterSources *s,int tab,int bit) {
    if (s->visited) return 0; // The actual page takes precedence, including Reset.
    s->count=0;
    if (!filter_source_choice(s,tab)) return 0;
    const FilterChoice *c=&s->choice;
    if (*c->query || c->extra || c->soon) return bit | (bit*RESTORE_DETAILS);
    if (c->tags || c->pinned || c->hero || c->series || c->weapon || c->month || c->year) return bit;
    return 0; // Sort order and individual favorites never hide a tab.
}

static int filter_request_sources(void) {
    return filter_request_source(&filter_summon_sources,PREMIUM_TAB,RESTORE_PREMIUM) |
           filter_request_source(&filter_quest_sources,QUEST_TAB,RESTORE_QUESTS);
}

static void filter_finish_source(FilterSources *s,int complete) {
    // As on the source screen, leave the list alone if nothing matched.
    if (complete) for (int i=0;i<s->count;i++) if (s->ids[i]>0) return;
    s->count=0;
}

// The server groups each source (-2) with its offers/stages (-3). Match
// one at a time so two separate offers cannot satisfy a single search.
static void filter_restore_sources(FILE *f,int calendar,int64_t now) {
    long start=ftell(f);
    char path[4160], *dates=NULL, *index=NULL;
    const FilterChoice *p=&filter_summon_sources.choice, *q=&filter_quest_sources.choice;
    if (p->year || p->month || q->year || q->month) {
        snprintf(path,sizeof path,"%s/filter-dates.json",filter_io.dir);
        dates=filter_read_index(path);
    }
    if ((filter_io.sources&RESTORE_PREMIUM) && (p->hero || p->weapon || p->series)) {
        snprintf(path,sizeof path,"%s/summon-filter.json",filter_io.dir);
        index=filter_read_index(path);
    }
    FilterSources *s=NULL;
    FilterRow row={0};
    int tab=0, complete=0;
    char line[8192];
    while (fgets(line,sizeof line,f)) {
        char *end=strchr(line,'\n');
        if (!end) break;
        *end=0;
        int pos=0;
        if (!strncmp(line,"-4\t",3)) { complete=1; break; }
        if (!strncmp(line,"-2\t",3)) {
            int kind,id,type;
            if (sscanf(line,"-2\t%d\t%d\t%d%n",&kind,&id,&type,&pos)!=3 || line[pos]!='\t' || id<=0) break;
            if (kind==FILTER_SUMMONS && (filter_io.sources&RESTORE_PREMIUM)) {
                s=&filter_summon_sources;
                tab=PREMIUM_TAB;
            } else if (kind==FILTER_QUESTS && (filter_io.sources&RESTORE_QUESTS)) {
                s=&filter_quest_sources;
                tab=QUEST_TAB;
            } else break;
            if (s->count>=FILTER_MAX) break;
            if (!calendar) s->choice.soon=0;
            row=(FilterRow){.id=id};
            snprintf(row.key,sizeof row.key,"%.511s",line+pos+1);
            filter_describe_row(&row,tab,type,dates,index);
            if (s->choice.pinned) for (int i=0;i<s->pin_count;i++)
                if (s->pins[i]==(unsigned int)id) row.favorite=1;
            s->ids[s->count++]=filter_matches(&s->choice,tab,&row) ? id : -id;
        } else if (s && !strncmp(line,"-3\t",3)) {
            if (s->ids[s->count-1]>0) continue;
            unsigned int flags;
            long long until;
            if (sscanf(line,"-3\t%u\t%lld%n",&flags,&until,&pos)!=2 || line[pos]!='\t') break;
            FilterDetail detail={flags,until>now ? until-now : 0,line+pos+1,NULL};
            row.details=&detail;
            if (filter_matches(&s->choice,tab,&row)) s->ids[s->count-1]=row.id;
            row.details=NULL;
        } else break;
    }
    free(index);
    free(dates);
    if (filter_io.sources&RESTORE_PREMIUM) filter_finish_source(&filter_summon_sources,complete);
    if (filter_io.sources&RESTORE_QUESTS) filter_finish_source(&filter_quest_sources,complete);
    if (!complete) fseek(f,start,SEEK_SET); // Older servers begin directly with links.
}
