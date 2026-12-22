// Native Unity adapter for iOS and desktop. Reuse the game's header delegate
// and message dialog, including its touch handler, focus and close animation.
#include "filter_options.h"
#ifndef FILTER_TAP_ADDRESS
#define FILTER_TAP_ADDRESS ((void *)tap)
#endif

static char filter_index_path[4096];

void bunker_filter_directory(const char *path) {
    if (path) snprintf(filter_index_path, sizeof filter_index_path, "%s/summon-filter.json", path);
}

enum { FILTER_CELLS=12, FILTER_PREVIOUS=12, FILTER_CLEAR=13, FILTER_NEXT=14, FILTER_BUTTONS=15 };
static struct {
    Method *show, *title, *size, *pos, *scale, *destroy, *color;
    void *presenter, *canvas;
    uint32_t trigger, dialog;
    void *buttons[FILTER_BUTTONS], *texts[FILTER_BUTTONS], *frame;
    int generation, shown, open, waiting, tab, page, total, matches, ready;
    FilterRow *rows;
    char *index;
    FilterChoice applied, draft;
} panel;

static void *filter_first(void *go, void *klass) {
    uint8_t yes = 1, no = 0;
    void *list = go ? filter_invoke(m_components,go,(void *[]){type_of(klass),&yes,&yes,&yes,&no,NULL}) : NULL;
    return array_length(list) ? array_item(list,0) : NULL;
}

static void *filter_object(uint32_t handle) {
    void *obj = handle ? search_ui.target(handle) : NULL;
    return obj && FIELD(obj,16,void *) ? obj : NULL;
}

static void filter_text(void *target, const char *label) {
    if (target) filter_invoke(m_set_text,target,(void *[]){il2cpp.string_new(label)});
}

static void filter_visible(void *go, uint8_t active) {
    if (go) filter_invoke(m_set_active,go,(void *[]){&active});
}

static void filter_place(void *go, float x, float y, float width, float height, float scale) {
    float mid[2]={.5f,.5f}, at[2]={x,y}, size[2]={width,height}, zoom[3]={scale,scale,1};
    void *tr = filter_invoke(m_go_tr,go,NULL);
    if (!tr) return;
    filter_invoke(m_anchor_min,tr,(void *[]){mid});
    filter_invoke(m_anchor_max,tr,(void *[]){mid});
    filter_invoke(panel.size,tr,(void *[]){size});
    filter_invoke(panel.pos,tr,(void *[]){at});
    filter_invoke(panel.scale,tr,(void *[]){zoom});
}

static void *filter_copy(void *original, void *parent, const char *name) {
    uint8_t no = 0;
    void *go = original ? filter_invoke(m_instantiate,NULL,(void *[]){original}) : NULL;
    void *tr = go ? filter_invoke(m_go_tr,go,NULL) : NULL;
    if (!tr) return NULL;
    filter_invoke(m_set_parent,tr,(void *[]){parent,&no});
    filter_invoke(m_set_name,go,(void *[]){il2cpp.string_new(name)});
    void *button = filter_first(go,k_button);
    void *action = button ? il2cpp.object_new(k_action) : NULL;
    void *callback=FILTER_TAP_ADDRESS;
    if (!action || !callback) {
        filter_invoke(panel.destroy,NULL,(void *[]){go});
        return NULL;
    }
    FIELD(action,f_method_ptr,void *) = callback;
    search_ui.assign(action,&FIELD(action,f_target,void *),go);
    FIELD(action,f_method,void *) = m_on_tap_help;
    filter_invoke(m_register_tap,button,(void *[]){action});
    filter_visible(go,1);
    return go;
}

static int filter_init_panel(void) {
    if (panel.ready) return panel.ready > 0;
    panel.ready = -1;
    const char *ns = "Dark.View.UserInterface.Dialog";
    panel.presenter = find_class(ns,"MessageDialogPresenter");
    panel.canvas = find_class("UnityEngine","Canvas");
    panel.show = find_method(find_class(ns,"DialogManager"),"ShowMessageWithoutLocalizeAsync",6,NULL);
    panel.title = find_method(find_class(ns,"DialogFrame"),"SetTitle",1,NULL);
    panel.size = find_method(k_rect,"set_sizeDelta",1,NULL);
    panel.pos = find_method(k_rect,"set_anchoredPosition",1,NULL);
    panel.scale = find_method(k_transform,"set_localScale",1,NULL);
    panel.destroy = find_method(k_object,"Destroy",1,NULL);
    panel.color = find_method(find_class("UnityEngine.UI","Graphic"),"set_color",1,NULL);
    if (!panel.presenter || !panel.canvas || !panel.show || !panel.title || !panel.size || !panel.pos ||
        !panel.scale || !panel.destroy || !panel.color || !search_ui.assign || !search_ui.target ||
        !search_ui.release || !search_ui.hold) {
        say("Filter: this player lacks a required Unity UI method");
        return 0;
    }
    panel.ready=1;
    return 1;
}

// The trigger stays outside the header's horizontal layout. Anchor to the
// canvas so the original top row keeps its size on wide and compact screens.
static void filter_trigger(void *header, int shown) {
    void *go = filter_object(panel.trigger);
    if (shown == panel.shown && (go || !shown)) return;
    panel.shown=shown;
    if (!shown) { filter_visible(go,0); return; }
    void *notice = FIELD(header,f_notice,void *);
    if (!notice) return;
    void *tr = filter_invoke(m_component_tr,notice,NULL), *canvas=NULL;
    for (int i=0; tr && i<16; i++,tr=filter_invoke(m_parent,tr,NULL)) {
        void *parent=filter_invoke(m_component_go,tr,NULL);
        if (parent && filter_invoke(m_get_component,parent,(void *[]){type_of(panel.canvas)})) canvas=tr;
    }
    void *rect=canvas ? filter_invoke(m_rect,canvas,NULL) : NULL;
    if (!rect) return;
    float w=FIELD(rect,24,float), h=FIELD(rect,28,float);
    if (w<=0 || h<=0) return;
    if (!go) {
        if (panel.trigger) search_ui.release(panel.trigger);
        panel.trigger=0;
        go=filter_copy(filter_invoke(m_component_go,notice,NULL),canvas,"bunker_filter");
        if (!go) return;
        panel.trigger=search_ui.hold(go,0);
        void *texts=components(go,k_text);
        void *label=NULL;
        for (size_t i=0;i<array_length(texts);i++) {
            void *part=array_item(texts,i);
            if (named(filter_invoke(m_component_go,part,NULL),"button_title")) label=part;
        }
        if (!label) { filter_visible(go,0); panel.ready=-1; return; }
        void *root=filter_invoke(m_go_tr,go,NULL);
        uint8_t no=0;
        void *title=filter_invoke(m_component_tr,label,NULL);
        filter_invoke(m_set_parent,title,(void *[]){root,&no});
        void *count=filter_invoke(m_child_count,root,NULL);
        int children=count ? FIELD(count,16,int) : 0;
        for (int j=0;j<children;j++) {
            void *child=filter_invoke(m_child,root,(void *[]){&j});
            if (child && child!=title) filter_visible(filter_invoke(m_component_go,child,NULL),0);
        }
        void *bg=il2cpp.object_new(k_gameobject);
        filter_invoke(m_go_ctor,bg,(void *[]){il2cpp.string_new("filter_background")});
        void *raw=filter_invoke(m_add_component,bg,(void *[]){type_of(k_rawimage)});
        void *back=filter_invoke(m_go_tr,bg,NULL);
        int first=0;
        filter_invoke(m_set_parent,back,(void *[]){root,&no});
        filter_invoke(m_sibling,back,(void *[]){&first});
        float tint[]={.17f,.16f,.15f,.85f};
        if (raw) filter_invoke(panel.color,raw,(void *[]){tint});
        filter_place(bg,0,0,152,54,1);
        filter_place(filter_invoke(m_component_go,label,NULL),0,0,150,54,1);
        filter_text(label,"Filter");
    }
    float unit=fminf(w/960,h/540);
    float x=shown==3 ? 252*unit-w/2 : w/2-(shown==1 ? 153 : 354)*unit;
    float y=h/2-(shown==3 ? 31 : shown==1 ? 88 : 95)*unit;
    filter_place(go,x,y,152,54,unit*.53f);
    filter_visible(go,1);
}

static void filter_read_index(void) {
    free(panel.index);
    panel.index=NULL;
    FILE *f=filter_index_path[0] ? fopen(filter_index_path,"rb") : NULL;
    if (!f) return;
    if (!fseek(f,0,SEEK_END)) {
        long size=ftell(f);
        if (size>0 && size<2*1024*1024 && !fseek(f,0,SEEK_SET)) {
            panel.index=malloc(size+1);
            if (panel.index) {
                size_t n=fread(panel.index,1,size,f);
                panel.index[n]=0;
            }
        }
    }
    fclose(f);
}

static void filter_utf8(void *s, char *out, size_t cap) {
    if (!s || strcmp(search_ui.class_name(search_ui.object_class(s)),"String")) return;
    const uint16_t *data=il2cpp.string_chars(s);
    int n=il2cpp.string_length(s);
    size_t at=0;
    for (int j=0;j<n && at+3<cap;j++) {
        unsigned v=data[j];
        if (v<128) out[at++]=(char)v;
        else {
            if (v>=2048) out[at++]=(char)(224|(v>>12));
            out[at++]=(char)((v<2048 ? 192 : 128)|((v>>6)&63));
            out[at++]=(char)(128|(v&63));
        }
    }
    out[at]=0;
}

static void unity_filter_rows(int kind, void *items, int count) {
    void *manager=filter_invoke(search_ui.dialogs,NULL,NULL);
    if (!manager || !count) return;
    free(panel.rows);
    panel.rows=calloc(count,sizeof *panel.rows);
    if (!panel.rows) return;
    int tab=kind==2 ? QUEST_TAB : filter_number(array_item(items,0),"<GachaLabelType>k__BackingField");
    panel.tab=tab>=0 && tab<=3 ? tab : PREMIUM_TAB;
    panel.total=count;
    panel.draft=panel.applied;
    panel.page=0;
    if (panel.tab==PREMIUM_TAB) filter_read_index();
    for (int i=0;i<count;i++) {
        FilterRow *r=panel.rows+i;
        void *item=array_item(items,i);
        void *name=filter_ref(item,kind==1 ? "<BannerAssetName>k__BackingField" : "<EventQuestName>k__BackingField");
        if (!name && kind==1) name=filter_ref(item,"<GachaAssetName>k__BackingField");
        filter_utf8(name,r->key,sizeof r->key);
        r->id=filter_number(item,kind==1 ? "<GachaId>k__BackingField" : "<EventQuestChapterId>k__BackingField");
        if (kind==1 && r->id>1000000000) r->id=(r->id-1000000000)/10;
        r->info=kind==1 ? filter_title(r->key) : NULL;
        snprintf(r->name,sizeof r->name,"%s",r->info ? r->info->title : r->key);
        filter_lower(r->name);
        r->tags=filter_tags(panel.tab,r,kind==1 ? filter_offer(item) : filter_number(item,"<EventQuestType>k__BackingField"));
        r->costumes=r->info ? r->info->costumes : NULL;
        if (panel.tab==PREMIUM_TAB && panel.index && strcmp(r->key,"bunker_all")) {
            char id[550];
            int len=snprintf(id,sizeof id,"\"%d:%s\":[",r->id,r->key);
            char *hit=strstr(panel.index,id);
            if (hit) r->costumes=hit+len;
        }
    }
    int size=1;
    uint8_t outside=0;
    panel.waiting=25;
    filter_invoke(panel.show,manager,(void *[]){&size,il2cpp.string_new("Filter"),il2cpp.string_new(" "),
                                               il2cpp.string_new("Apply"),NULL,&outside});
}

// A page holds three rows of four controls. The last row is always navigation.
enum { PICK_TAG, PICK_RARITY, PICK_WEAPON, PICK_HERO, PICK_SERIES, PICK_ALPHA, PICK_REVERSE, PICK_PAGE, PICK_KEY };
typedef struct { const char *name; int action, value; } FilterOption;
static FilterOption filter_cells[FILTER_CELLS];
static int filter_pages;

static const char *filter_page(void) {
    static const char *const premium[]={"Free","Paid gems","Multi-step","Crossover","Festival","Anniversary","Guaranteed","Gems","Tickets","Elemental"};
    static const char *const quests[]={"Daily","Record","Variation","Tower","Board","Dungeon","Other","Character","Guerrilla","Once a day","Crossover","Anniversary"};
    static const char *const event[]={"Blazing","Cascading","Tempestuous","Aurora","Gloomy","Crossover","Standard","Bronze","Silver","Gold","Vol. 1","Vol. 2","Vol. 3"};
    static const char *const chapter[]={"Girl","Sun","Moon","World","Memories","Ch. 1","Ch. 2","Ch. 3","Ch. 4","Ch. 5","Ch. 6","Ch. 7","Ch. 8","Ch. 9","Ch. 10","Ch. 11","Ch. 12"};
    static const char *const weapons[]={"1H Sword","Spear","2H Sword","Fists","Staff","Gun"};
    static const char *const stars[]={"2 stars","3 stars","4 stars"};
    static const char *const labels[]={"Subquests","Premium","Event","Chapter"};
    static const char *const *const by_tab[]={quests,premium,event,chapter};
    static const int lengths[]={FILTER_SIZE(quests),FILTER_SIZE(premium),FILTER_SIZE(event),FILTER_SIZE(chapter)};
    static char keys[36][2];
    memset(filter_cells,0,sizeof filter_cells);
    int tag_pages=(lengths[panel.tab]+11)/12;
    int heroes=(FILTER_SIZE(filter_heroes)+11)/12, series=(FILTER_SIZE(filter_series)+11)/12;
    int hero_page=2+tag_pages, series_page=hero_page+heroes;
    int search=panel.tab==PREMIUM_TAB ? series_page+series : 1+tag_pages;
    filter_pages=search+3;
    if (!panel.page) {
        filter_cells[0]=(FilterOption){labels[panel.tab],PICK_PAGE,1};
        filter_cells[1]=(FilterOption){"A to Z",PICK_ALPHA,0};
        filter_cells[2]=(FilterOption){"Reverse",PICK_REVERSE,0};
        filter_cells[3]=(FilterOption){"Search",PICK_PAGE,search};
        if (panel.tab==PREMIUM_TAB) {
            filter_cells[4]=(FilterOption){"Character",PICK_PAGE,hero_page};
            filter_cells[5]=(FilterOption){"Series",PICK_PAGE,series_page};
            filter_cells[6]=(FilterOption){"Weapon",PICK_PAGE,tag_pages+1};
            for (int i=0;i<3;i++) filter_cells[8+i]=(FilterOption){stars[i],PICK_RARITY,1<<(i+2)};
        }
        filter_cells[11]=(FilterOption){"Erase",PICK_KEY,-1};
        return "Filter";
    }
    for (int i=0;i<FILTER_CELLS;i++) {
        FilterOption *o=filter_cells+i;
        if (panel.page<=tag_pages) {
            int bit=(panel.page-1)*12+i;
            if (bit<lengths[panel.tab]) *o=(FilterOption){by_tab[panel.tab][bit],PICK_TAG,1<<bit};
        } else if (panel.page>=search) {
            int key=(panel.page-search)*12+i;
            keys[key][0]="abcdefghijklmnopqrstuvwxyz0123456789"[key];
            *o=(FilterOption){keys[key],PICK_KEY,keys[key][0]};
        } else if (panel.page<hero_page) {
            if (i<6) *o=(FilterOption){weapons[i],PICK_WEAPON,1<<(i+1)};
        } else if (panel.page<series_page) {
            int j=(panel.page-hero_page)*12+i;
            if (j<FILTER_SIZE(filter_heroes)) *o=(FilterOption){filter_heroes[j],PICK_HERO,j+1};
        } else {
            int j=(panel.page-series_page)*12+i;
            if (j<FILTER_SIZE(filter_series)) *o=(FilterOption){filter_series[j],PICK_SERIES,j+1};
        }
    }
    return panel.page<=tag_pages ? labels[panel.tab] : panel.page>=search ? "Search" :
        panel.page<hero_page ? "Preferred weapon" : panel.page<series_page ? "Character" : "Series";
}

static int filter_choice(FilterOption option, int change) {
    FilterChoice *d=&panel.draft;
    int *field=NULL;
    switch (option.action) {
        case PICK_TAG: field=&d->tags; break;
        case PICK_RARITY: field=&d->rarity; break;
        case PICK_WEAPON: field=&d->weapon; break;
        case PICK_HERO: field=&d->hero; break;
        case PICK_SERIES: field=&d->series; break;
        case PICK_ALPHA: if (change) d->alpha^=1; return d->alpha;
        case PICK_REVERSE: if (change) d->reverse^=1; return d->reverse;
        case PICK_PAGE: if (change) panel.page=option.value; return 0;
        case PICK_KEY:
            if (change) {
                size_t n=strlen(d->query);
                if (option.value<0) { if (n) d->query[n-1]=0; }
                else if (n+1<sizeof d->query) { d->query[n]=(char)option.value; d->query[n+1]=0; }
            }
            return 0;
        default: return 0;
    }
    if (option.action==PICK_HERO || option.action==PICK_SERIES) {
        if (change) *field=(*field==option.value ? 0 : option.value);
        return *field==option.value;
    }
    if (change) *field^=option.value;
    return (*field&option.value)!=0;
}

static void filter_render(void) {
    const char *page=filter_page();
    char title[164];
    int indices[FILTER_MAX];
    panel.matches=filter_indices(&panel.draft,panel.tab,panel.rows,panel.total,indices);
    snprintf(title,sizeof title,"%s  %s  %d / %d",page,panel.draft.query,panel.matches,panel.total);
    filter_invoke(panel.title,panel.frame,(void *[]){il2cpp.string_new(title)});
    for (int i=0;i<FILTER_CELLS;i++) {
        FilterOption o=filter_cells[i];
        filter_visible(panel.buttons[i],o.name!=NULL);
        if (o.name) {
            char label[150];
            snprintf(label,sizeof label,"%s%s",filter_choice(o,0) ? "+ " : "",o.name);
            filter_text(panel.texts[i],label);
        }
    }
    filter_text(panel.texts[FILTER_PREVIOUS],panel.page ? "< Prev" : "Last");
    filter_text(panel.texts[FILTER_CLEAR],panel.page ? "Menu" : "Reset");
    filter_text(panel.texts[FILTER_NEXT],panel.page+1<filter_pages ? "Next >" : "Menu");
    filter_text(filter_ref(panel.frame,"_okButtonText"),panel.matches ? "Apply" : "Close");
}

static int unity_filter_tap(void *target) {
    // A late tap on a destroyed control must never be treated as HeaderButtons.
    if (!target || !search_ui.object_class || search_ui.object_class(target)!=k_gameobject) return 0;
    if (target==filter_object(panel.trigger) && !panel.dialog && !panel.waiting) panel.open=1;
    else if (filter_object(panel.dialog)) {
        for (int i=0;i<FILTER_BUTTONS;i++) if (panel.buttons[i]==target) {
            if (i==FILTER_PREVIOUS) panel.page=(panel.page+filter_pages-1)%filter_pages;
            else if (i==FILTER_NEXT) panel.page=(panel.page+1)%filter_pages;
            else if (i==FILTER_CLEAR) {
                if (!panel.page) panel.draft=(FilterChoice){0};
                panel.page=0;
            } else filter_choice(filter_cells[i],1);
            filter_render();
            break;
        }
    }
    return 1;
}

static int filter_dialog(void *presenter) {
    void *view=filter_ref(presenter,"_view");
    void *parent=filter_ref(view,"_dialogContent");
    void *frame=filter_ref(presenter,"_frame");
    void *ok=filter_ref(frame,"_okButton");
    if (!parent || !ok || !frame) return 0;
    void *original=filter_invoke(m_component_go,ok,NULL);
    void *size=filter_invoke(m_rect,parent,NULL);
    float width=size ? FIELD(size,24,float) : 0, height=size ? FIELD(size,28,float) : 0;
    if (width<=0 || height<=0) return 0;
    panel.frame=frame;
    filter_text(filter_ref(view,"_message"),"");
    for (int i=0;i<FILTER_BUTTONS;i++) {
        void *button=filter_copy(original,parent,"bunker_filter_choice");
        if (!button) return -1;
        panel.buttons[i]=button;
        panel.texts[i]=filter_first(button,k_text);
        int columns=i<FILTER_CELLS ? 4 : 3;
        float x=((i%columns+.5f)/columns-.5f)*width;
        float y=(1.5f-(i<FILTER_CELLS ? i/4 : 3))*height/4;
        float scale=fminf(height/346.f,width/(columns*248.f));
        filter_place(button,x,y,width*.96f/(columns*scale),height*.22f/scale,scale);
    }
    panel.dialog=search_ui.hold(presenter,0);
    filter_render();
    return 1;
}

static int unity_filter_selection(int *out, int count) {
    if (!panel.rows || panel.total!=count || panel.generation!=search_ui.generation) return -1;
    int n=filter_indices(&panel.applied,panel.tab,panel.rows,count,out);
    if (!n) return -1;
    if (n==count) {
        for (int i=0;i<count;i++) if (out[i]!=i) return n;
        return 0;
    }
    return n;
}

static int unity_filter_poll(void *header, int shown) {
    if (!filter_init_panel()) return 0;
    if (panel.generation!=search_ui.generation) {
        if (panel.dialog) search_ui.release(panel.dialog);
        panel.generation=search_ui.generation;
        panel.dialog=panel.open=panel.waiting=0;
        panel.applied=(FilterChoice){0};
        free(panel.rows); panel.rows=NULL;
        free(panel.index); panel.index=NULL;
        if (panel.trigger) {
            void *old=filter_object(panel.trigger);
            if (old) filter_invoke(panel.destroy,NULL,(void *[]){old});
            search_ui.release(panel.trigger);
            panel.trigger=0;
        }
        panel.shown=0;
    }
    filter_trigger(header,shown);
    if (panel.waiting) {
        --panel.waiting;
        void *dialog=filter_screen(panel.presenter);
        if (dialog && filter_dialog(dialog)) panel.waiting=0;
    } else if (panel.dialog && shown) {
        void *dialog=filter_object(panel.dialog);
        if (dialog && filter_active(dialog)) return 0;
        search_ui.release(panel.dialog);
        panel.dialog=0;
        if (panel.matches) {
            panel.applied=panel.draft;
            return -2;
        }
    } else if (panel.open && shown) {
        panel.open=0;
        return -1;
    }
    return 0;
}
