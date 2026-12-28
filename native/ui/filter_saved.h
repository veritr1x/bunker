// A per-tab preference file holds filters and stable IDs, never list positions.
// Keep favorites outside the current calendar window when saving a shorter list.
static struct {
    int count;
    unsigned int pins[FILTER_MAX];
    char path[4160];
} filter_saved;

static unsigned int filter_pin_id(const FilterRow *r) {
    if (r->id>0) return (unsigned int)r->id;
    unsigned int h=5381;
    for (const unsigned char *p=(const unsigned char *)r->key;*p;p++) h=h*33u+*p;
    return h|0x80000000u;
}

static void filter_preferences(int restore) {
    filter_saved.count=0;
    if (!*filter_io.dir) return;
    snprintf(filter_saved.path,sizeof filter_saved.path,"%s/filter-choice-%d.txt",filter_io.dir,panel.tab);
    FILE *f=fopen(filter_saved.path,"rb");
    if (!f) return;
    FilterChoice c={0};
    char line[256];
    if (fgets(line,sizeof line,f) &&
        sscanf(line,"v1 %d %d %d %d %d %d %u %d %d %d %d %d",
               &c.tags,&c.weapon,&c.hero,&c.series,&c.sort,&c.reverse,&c.extra,
               &c.year,&c.month,&c.pinned,&c.soon,&c.this_run)>=11 &&
        c.hero>=0 && c.hero<=FILTER_SIZE(filter_heroes) && c.series>=0 && c.series<=FILTER_SIZE(filter_series) &&
        c.sort>=0 && c.sort<=ORDER_END && c.month>=0 && c.month<=12 &&
        fgets(line,sizeof line,f)) {
        line[strcspn(line,"\r\n")]=0;
        snprintf(c.query,sizeof c.query,"%.40s",line);
        if (restore) panel.draft=c;
        while (filter_saved.count<FILTER_MAX && fscanf(f,"%u",&filter_saved.pins[filter_saved.count])==1)
            ++filter_saved.count;
    }
    fclose(f);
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

static void filter_save_preferences(void) {
    if (!filter_saved.path[0]) return;
    FILE *f=fopen(filter_saved.path,"wb");
    if (!f) return;
    FilterChoice *c=&panel.applied;
    fprintf(f,"v1 %d %d %d %d %d %d %u %d %d %d %d %d\n%.*s\n",
            c->tags,c->weapon,c->hero,c->series,c->sort,c->reverse,c->extra,
            c->year,c->month,c->pinned,c->soon,c->this_run,(int)strcspn(c->query,"\r\n"),c->query);
    for (int j=0;j<filter_saved.count;j++) fprintf(f,"%u\n",filter_saved.pins[j]);
    fclose(f);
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
