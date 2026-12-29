// A per-tab preference file holds filters and stable IDs, never list positions.
// Keep favorites outside the current calendar window when saving a shorter list.
static struct {
    int count;
    unsigned int pins[FILTER_MAX];
    char path[4160];
    FilterChoice choice;
} filter_saved;

static unsigned int filter_pin_id(const FilterRow *r) {
    if (r->id>0) return (unsigned int)r->id;
    unsigned int h=5381;
    for (const unsigned char *p=(const unsigned char *)r->key;*p;p++) h=h*33u+*p;
    return h|0x80000000u;
}

static void filter_preferences(int restore) {
    filter_saved.count=0;
    filter_saved.path[0]=0;
    filter_saved.choice=(FilterChoice){0};
    for (int i=0;i<panel.total;i++) panel.rows[i].favorite=0;
    if (!*filter_io.dir) return;
    snprintf(filter_saved.path,sizeof filter_saved.path,"%s/filter-choice-%d.txt",filter_io.dir,panel.tab);
    if (filter_load_choice(filter_saved.path,&filter_saved.choice,filter_saved.pins,&filter_saved.count,FILTER_MAX) && restore)
        panel.draft=filter_saved.choice;
    for (int i=0;i<panel.total;i++) {
        unsigned int id=filter_pin_id(panel.rows+i);
        for (int j=0;j<filter_saved.count;j++) if (filter_saved.pins[j]==id) panel.rows[i].favorite=1;
    }
}

static void filter_pin(FilterRow *row) {
    unsigned int id=filter_pin_id(row);
    for (int j=0;j<filter_saved.count;j++) if (filter_saved.pins[j]==id) {
        filter_saved.pins[j]=filter_saved.pins[--filter_saved.count];
        row->favorite=0;
        return;
    }
    if (filter_saved.count<FILTER_MAX) {
        filter_saved.pins[filter_saved.count++]=id;
        row->favorite=1;
    }
}

static int filter_write_preferences(const FilterChoice *c) {
    if (!filter_saved.path[0]) return 0;
    FILE *f=fopen(filter_saved.path,"wb");
    if (!f) return 0;
    fprintf(f,"v1 %d %d %d %d %d %d %u %d %d %d %d %d\n%.*s\n",
            c->tags,c->weapon,c->hero,c->series,c->sort,c->reverse,c->extra,
            c->year,c->month,c->pinned,c->soon,c->this_run,(int)strcspn(c->query,"\r\n"),c->query);
    for (int j=0;j<filter_saved.count;j++) fprintf(f,"%u\n",filter_saved.pins[j]);
    int ok=!ferror(f);
    return !fclose(f) && ok;
}

static void filter_save_preferences(void) {
    if (filter_write_preferences(&panel.applied)) filter_saved.choice=panel.applied;
}

// Keep the saved search, including criteria unavailable in this calendar.
static int filter_banner_favorite(int tab, int id, int toggle) {
    if (tab!=panel.tab || !panel.rows || id<=0) return -1;
    for (int i=0;i<panel.total;i++) {
        FilterRow *row=panel.rows+i;
        if (row->id!=id) continue;
        if (toggle) {
            filter_pin(row);
            // Multiple draw steps can share one favorite ID.
            for (int j=i+1;j<panel.total;j++)
                if (panel.rows[j].id==id) panel.rows[j].favorite=row->favorite;
            FilterChoice saved=filter_saved.choice;
            // Unity needs a nonempty list. Exit Favorites when its last
            // visible match is removed, preserving all other criteria.
            int clear=panel.applied.pinned && !row->favorite;
            for (int j=0;clear && j<panel.total;j++)
                if (filter_matches(&panel.applied,tab,panel.rows+j)) clear=0;
            if (clear) saved.pinned=0;
            if (!filter_write_preferences(&saved)) filter_preferences(0);
            else if (clear) panel.applied.pinned=filter_saved.choice.pinned=0;
        }
        return row->favorite;
    }
    return -1;
}

static void filter_free_rows(void) {
    free(panel.rows); panel.rows=NULL;
    free(panel.detail_data); panel.detail_data=NULL;
    free(panel.details); panel.details=NULL;
    panel.live=panel.calendar=0;
}

static void filter_read_details(void) {
    if (!filter_io.token) return;
    char path[4160];
    snprintf(path,sizeof path,"%s/filter-rows.tsv",filter_io.dir);
    char *data=panel.detail_data=filter_read_index(path);
    long long token,now;
    int mode;
    if (!data || sscanf(data,"%lld%d%lld",&token,&mode,&now)!=3 || token!=filter_io.token) return;
    size_t n=0;
    for (char *p=data;*p;p++) if (*p=='\n') n++;
    if (!n || n>100000) return;
    FilterDetail *detail=panel.details=calloc(n,sizeof *detail);
    if (!detail) return;
    panel.live=1;
    panel.calendar=mode;
    char *line=strchr(data,'\n')+1;
    while (*line) {
        char *next=strchr(line,'\n');
        if (!next) break;
        *next++=0;
        if (*line=='-') { line=next; continue; } // Source rows already matched.
        char *fields=line;
        long slot=strtol(fields,&fields,10);
        unsigned long flags=strtoul(fields,&fields,10);
        long long end=strtoll(fields,&fields,10);
        if (slot>=0 && slot<panel.total && *fields=='\t') {
            FilterRow *row=panel.rows+slot;
            *detail=(FilterDetail){(uint32_t)flags,end>now ? end-now : 0,fields+1,row->details};
            row->details=detail++;
        }
        line=next;
    }
}
