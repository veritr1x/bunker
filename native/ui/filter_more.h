// All tabs use the same 432-unit dialog. Keep the results and date controls
// inside its scrolling-free area, above the query and live match count.
static void filter_option(int bit,const char *name,int col,int columns,float y) {
    float width=432.f/columns;
    filter_check(EXTRA,bit,name,(panel.draft.extra>>bit)&1,col*width,y,width);
}
// Pair each range label with its live value. Both halves are tap targets.
static void filter_link(int page,const char *name,const char *value,float left,float y,int active) {
    char label[48];
    snprintf(label,sizeof label,"%s  >",value);
    filter_cell(PAGE,page,name,left,y,113,34,SKIN_TAB0,-1,1);
    filter_cell(PAGE,page,label,left+113,y,97,34,active ? SKIN_TAB1 : SKIN_BAR,-1,1);
}
static void filter_back(int page,const char *name) {
    filter_cell(PAGE,page,name,140,-123,152,32,SKIN_FIELD,-1,1);
}
static const char *filter_band(int bits, const char **values) {
    if (!bits) return "Any";
    for (int i=0;i<4;i++) if (bits==(1<<i)) return values[i];
    return "Multiple";
}

static void filter_rewards(float top) {
    static const char *names[]={"Gems","Weapons","Costumes","Materials","Items","Companions","Other"};
    filter_group("Reward type",top,NONE,0,0);
    for (int i=0;i<7;i++) filter_option(12+i,names[i],i%3,3,top-35-33*(i/3));
}

static void filter_more(void) {
    int shop=panel.tab==SHOP_TAB, exchange=panel.tab==EXCHANGE_TAB;
    if (panel.page==RANGES) {
        static const char *stamina[]={"0","1-10","11-20","21+"};
        static const char *power[]={"Up to 30k","30k-100k","100k-200k","Over 200k"};
        filter_group("Stamina cost",119,NONE,0,0);
        filter_group("Recommended force",44,NONE,0,0);
        for (int i=0;i<4;i++) {
            filter_option(23+i,stamina[i],i,4,83);
            filter_option(27+i,power[i],i%2,2,8-34*(i/2));
        }
        filter_back(MORE,"<  Quest filters");
        return;
    }
    if (panel.tab==QUEST_TAB) {
        filter_check(EXTRA,5,"Uncleared",panel.draft.extra&32,0,119,216);
        filter_check(EXTRA,6,"Unfinished missions",panel.draft.extra&64,216,119,216);
        const char *levels[]={"Normal","Hard","Very Hard","EX Hard"};
        for (int i=0;i<4;i++) filter_option(19+i,levels[i],i,4,85);
        filter_rewards(50);
        const char *stamina[]={"0","1-10","11-20","21+"};
        const char *force[]={"Up to 30k","30-100k","100-200k","Over 200k"};
        int cost=(panel.draft.extra>>23)&15, power=(panel.draft.extra>>27)&15;
        filter_link(RANGES,"Stamina",filter_band(cost,stamina),0,-113,cost);
        filter_link(RANGES,"Force",filter_band(power,force),222,-113,power);
    } else if (shop || exchange) {
        if (shop) {
            filter_option(9,"Free",0,2,119);filter_option(10,"Discounted",1,2,119);
            filter_option(1,"In stock",0,2,85);filter_option(11,"Limited time",1,2,85);
            filter_group("Price (JPY)",49,NONE,0,0);
            const char *prices[]={"1-999","1000-2999","3000-5999","6000+"};
            // The two full four-digit ranges need room before the next box.
            const float edges[]={0,89,216,343,432};
            for (int i=0;i<4;i++)
                filter_check(EXTRA,23+i,prices[i],(panel.draft.extra>>(23+i))&1,
                             edges[i],16,edges[i+1]-edges[i]);
            filter_group("Pack contents",-16,NONE,0,0);
            const char *contents[]={"Gems","Weapons","Costumes","Materials","Items","Companions","Other"};
            for (int i=0;i<7;i++) filter_option(12+i,contents[i],i%3,3,-49-32*(i/3));
        } else {
            filter_option(7,"Currency owned",0,2,119);filter_option(0,"Affordable",1,2,119);
            filter_option(1,"In stock",0,2,85);filter_option(2,"Missing costume",1,2,85);
            filter_option(8,"Missing weapon",0,2,51);
            filter_rewards(14);
        }
    } else {
        filter_group("Draw options",119,NONE,0,0);
        filter_option(0,"Affordable",0,2,81);filter_option(1,"Draws remaining",1,2,81);
        if (panel.tab==PREMIUM_TAB) {
            filter_option(3,"Guaranteed 4-star",0,2,44);filter_option(2,"Missing costume",1,2,44);
            filter_option(31,"Has pity",0,2,7);filter_option(4,"Pity ready",1,2,7);
        } else filter_rewards(40);
    }
    if (panel.calendar) filter_check(SOON,0,"Ends in 7 days",panel.draft.soon,216,
        panel.tab==EXCHANGE_TAB ? 51 : panel.tab==SHOP_TAB ? -113 : panel.tab==QUEST_TAB ? -49 : -119,216);
}

static void filter_dates(void) {
    FilterChoice *d=&panel.draft;
    const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    filter_group("Release year",119,NONE,0,0);
    char year[12];
    for (int j=0;j<4;j++) {
        snprintf(year,sizeof year,"%d",2021+j);
        filter_check(YEAR,2021+j,year,d->year==2021+j,j*108,83,108);
    }
    filter_group("Release month",44,NONE,0,0);
    for (int j=0;j<12;j++) filter_check(MONTH,j+1,months[j],d->month==j+1,108*(j%4),8-34*(j/4),108);
    filter_back(SORTING,"<  Sort");
}

static void filter_preview(int *indices) {
    filter_check(PINNED,0,"Favorites only",panel.draft.pinned,0,119,216);
    filter_cell(NONE,0,panel.draft.this_run ? "Pin to top  /  Run date" : "Pin to top  /  First release",
                216,119,216,28,SKIN_BAR,-1,1);
    if (panel.offset>=panel.matches) panel.offset=panel.matches ? (panel.matches-1)/6*6 : 0;
    for (int i=0;i<6 && i+panel.offset<panel.matches;i++) {
        int index=indices[i+panel.offset];
        FilterRow *r=panel.rows+index;
        char label[256],date[32]="Unknown";
        if (r->year) snprintf(date,sizeof date,"%04d-%02d-%02d",r->year,r->month,r->day);
        const char *title=r->info ? r->info->title : r->key;
        int rerun=r->first_start<r->run_start;
        int n=0,letters=rerun ? 8 : 0;
        while (title[n] && letters<35 && n<200) {
            if (((unsigned char)title[n]&192)!=128) letters++;
            n++;
        }
        while (title[n] && ((unsigned char)title[n]&192)==128) ++n;
        snprintf(label,sizeof label,"%s%.*s%s",rerun ? "Rerun · " : "",n,title,title[n] ? "..." : "");
        // Some quest names contain explicit breaks for the narrow game
        // sidebar. The preview has one row per result, including its date.
        for (char *p=label;*p;p++) if (*p=='\r' || *p=='\n') *p=' ';
        filter_check(PIN,index,label,r->favorite,0,83-34*i,319);
        filter_cell(PIN,index,date,319,83-34*i,113,32,SKIN_CLEAR,-1,1);
    }
    if (panel.offset) filter_cell(LIST_MOVE,-6,"Prev",0,-128,104,30,SKIN_FRAME,-1,1);
    if (panel.matches>panel.offset+6) filter_cell(LIST_MOVE,6,"Next",328,-128,104,30,SKIN_FRAME,-1,1);
    char label[36];
    snprintf(label,sizeof label,"%d / %d",panel.matches ? panel.offset/6+1 : 0,(panel.matches+5)/6);
    filter_cell(NONE,0,label,104,-128,224,30,SKIN_CLEAR,-1,1);
}
