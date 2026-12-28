// Only a local server can answer inventory queries. Never block Unity's
// update loop on SQLite, or follow a response to a different page.
static struct {
    char dir[4096];
    int request;
    int64_t token, until, restore;
} filter_io;

static void filter_io_reset(int kind,int64_t ms) {
    filter_io.request=0;
    filter_io.token=0;
    filter_io.restore=kind ? ms+550 : 0;
    const char *end=strrchr(select_label_path,'/');
    if (end) snprintf(filter_io.dir,sizeof filter_io.dir,"%.*s",(int)(end-select_label_path),select_label_path);
}

static void filter_query(int kind,void *items,int count,int request,int64_t ms) {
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

static int filter_reply(int64_t ms) {
    if (!filter_io.request) return 0;
    if (filter_io.token) {
        char path[4160];
        snprintf(path,sizeof path,"%s/filter-rows.tsv",filter_io.dir);
        FILE *f=fopen(path,"rb");
        long long token=0;
        if (f) { if (fscanf(f,"%lld",&token)!=1) token=0; fclose(f); }
        if (token!=filter_io.token) {
            if (ms<filter_io.until) return 0;
            filter_io.token=0;
        }
    }
    int request=filter_io.request;
    filter_io.request=0;
    return request;
}
