// Only a local server can answer inventory queries. Never block Unity's
// update loop on SQLite, or follow a response to a different page.
static struct {
    char dir[4096];
    int request;
    int64_t token, until, restore;
} filter_io;

// Remember applied filters for this session. Row positions change with
// sorting and the calendar. Only stable IDs carry over to Exchange.
typedef struct { int count, ids[FILTER_MAX]; } FilterSources;
static FilterSources filter_summon_sources, filter_quest_sources;

static FilterSources *filter_sources(int kind, void *items) {
    if (kind==FILTER_QUESTS) return &filter_quest_sources;
    if (kind==FILTER_SUMMONS && filter_number(array_item(items,0),"<GachaLabelType>k__BackingField")==1)
        return &filter_summon_sources;
    return NULL;
}

static void filter_remember_sources(int kind,void *items,int count,const uint8_t *visible) {
    FilterSources *s=filter_sources(kind,items);
    if (!s) return;
    s->count=0;
    for (int i=0;i<count;i++) {
        void *row=array_item(items,i);
        int id=kind==FILTER_SUMMONS ? filter_summon_id(row) : filter_number(row,"<EventQuestChapterId>k__BackingField");
        if (id>0) s->ids[s->count++]=visible[i] ? id : -id;
    }
}

static int filter_source_hidden(const FilterSources *s,int id) {
    int hidden=0;
    for (int i=0;i<s->count;i++) {
        if (s->ids[i]==id) return 0; // Another draw step for the same banner matched.
        if (s->ids[i]==-id) hidden=1;
    }
    return hidden;
}

// Link records precede the offers. An unknown or matching source keeps a
// shared exchange visible. Shops with no link retain their usual filters.
static void filter_exchange_links(FILE *f,int count) {
    char line[128];
    uint8_t keep[FILTER_MAX]={0};
    if (!fgets(line,sizeof line,f)) return; // remainder of the token header
    while (fgets(line,sizeof line,f) && line[0]=='-') {
        int slot,kind,id;
        if (sscanf(line,"-1\t%d\t%d\t%d",&slot,&kind,&id)!=3 || slot<0 || slot>=count || id<=0) continue;
        const FilterSources *s=kind==FILTER_SUMMONS ? &filter_summon_sources :
                               kind==FILTER_QUESTS ? &filter_quest_sources : NULL;
        if (!s || !filter_source_hidden(s,id)) keep[slot]=1;
        filter_hidden_exchange[slot]=!keep[slot];
    }
    // Unity requires at least one tab, even on a short calendar window.
    for (int i=0;i<count;i++) if (!filter_hidden_exchange[i]) return;
    memset(filter_hidden_exchange,0,sizeof filter_hidden_exchange);
}

static void filter_io_reset(int kind,int64_t ms) {
    filter_io.request=0;
    filter_io.token=0;
    filter_io.restore=kind ? ms+550 : 0;
    const char *end=strrchr(select_label_path,'/');
    if (end) snprintf(filter_io.dir,sizeof filter_io.dir,"%.*s",(int)(end-select_label_path),select_label_path);
}

static void filter_query(int kind,void *items,int count,int request,int64_t ms) {
    if (kind==FILTER_EXCHANGE) memset(filter_hidden_exchange,0,sizeof filter_hidden_exchange);
    if (request==-3) {
        // Restore may legitimately return no selection (e.g. zero matches).
        FilterSources *s=filter_sources(kind,items);
        if (s) s->count=0;
    }
    filter_io.restore=0;
    filter_io.request=request;
    filter_io.until=ms;
    filter_io.token=0;
    if (!*filter_io.dir) return;
    char path[4160], tmp[4160];
    snprintf(path,sizeof path,"%s/filter-ready",filter_io.dir);
    struct stat info;
    if (stat(path,&info)) return;
    snprintf(path,sizeof path,"%s/filter-request",filter_io.dir);
    snprintf(tmp,sizeof tmp,"%s/filter-request.tmp",filter_io.dir);
    FILE *f=fopen(tmp,"wb");
    if (!f) return;
    int64_t token=ms*1000+search_ui.generation%1000;
    fprintf(f,"%lld %d %d\n",(long long)token,kind,count);
    for (int i=0;i<count;i++) {
        int id,type;
        filter_row_data(kind,array_item(items,i),&id,&type);
        fprintf(f,"%d %d\n",id,type);
    }
    if (fclose(f)) return;
    remove(path);
    if (rename(tmp,path)) return;
    filter_io.token=token;
    filter_io.until=ms+3500;
}

static int filter_reply(int64_t ms,int kind,int count) {
    if (!filter_io.request) return 0;
    if (filter_io.token) {
        char path[4160];
        snprintf(path,sizeof path,"%s/filter-rows.tsv",filter_io.dir);
        FILE *f=fopen(path,"rb");
        long long token=0;
        if (f) {
            if (fscanf(f,"%lld",&token)!=1) token=0;
            if (token==filter_io.token && kind==FILTER_EXCHANGE) filter_exchange_links(f,count);
            fclose(f);
        }
        if (token!=filter_io.token) {
            if (ms<filter_io.until) return 0;
            filter_io.token=0;
        }
    }
    int request=filter_io.request;
    filter_io.request=0;
    return request;
}
