// Native Unity adapter for iOS and desktop. Reuse the game's header delegate
// and message dialog, including its touch handler, focus and close animation.
#define BUNKER_FILTER_UNITY
#include "filter_options.h"
#ifndef FILTER_TAP_ADDRESS
#define FILTER_TAP_ADDRESS ((void *)tap)
#endif

static char filter_index_path[4096], filter_date_path[4096], filter_faces[4096];

void bunker_filter_directory(const char *path) {
    if (!path) return;
    bunker_select_directory(path);
    snprintf(filter_index_path, sizeof filter_index_path, "%s/summon-filter.json", path);
    snprintf(filter_date_path, sizeof filter_date_path, "%s/filter-dates.json", path);
    snprintf(filter_faces, sizeof filter_faces, "%s/filter-faces", path);
}

enum { FILTER_BUTTONS=50 };
enum FilterPage { OFFERS, CHARACTERS, SORTING, HEROES, SERIES, SEARCH, MORE, LIST, DATES, RANGES };
enum FilterAction { NONE, PAGE, TAG, WEAPON, HERO, FAMILY, CLEAR_TAG,
                    CLEAR_WEAPON, SORT_BY, DESCENDING, RESET, LETTER, NEXT, PREVIOUS,
                    EXTRA, PIN, PINNED, YEAR, MONTH, SOON, LIST_MOVE, DATE_SOURCE };
typedef struct {
    void *go, *text, *fill, *mark, *symbol;
    enum FilterAction action;
    int value;
} FilterControl;
static struct {
    Method *show, *size, *pos, *scale, *destroy, *color, *alignment, *wrap, *pivot;
    Method *safe, *screen_width, *font, *auto_size, *result, *get_pos, *get_size;
    Method *keyboard_open, *keyboard_text, *keyboard_status, *keyboard_active;
    uint32_t keyboard;
    char previous_query[sizeof ((FilterChoice *)0)->query];
    void *presenter, *canvas;
    uint32_t trigger, dialog, textures[SKIN_COUNT], portraits[FILTER_SIZE(filter_portraits)];
    FilterControl opener, controls[FILTER_BUTTONS];
    void *frame, *parent, *notice, *view;  // the last: the summon screen whose row holds the opener and Skills
    float places[4][2];  // the opener's place on Summons, by filter_skills
    uint8_t heroes[FILTER_SIZE(filter_heroes)], series[FILTER_SIZE(filter_series)];
    int has_costumes, has_dates;
    float scale_ui;
    int used, offset, available, applied_mark, in_row, place;
    int generation, shown, open, waiting, tab, page, total, matches, ready;
    FilterRow *rows;
    FilterDetail *details;
    char *detail_data;
    int live, calendar;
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
    filter_invoke(panel.pivot,tr,(void *[]){mid});
    filter_invoke(m_anchor_min,tr,(void *[]){mid});
    filter_invoke(m_anchor_max,tr,(void *[]){mid});
    filter_invoke(panel.size,tr,(void *[]){size});
    filter_invoke(panel.pos,tr,(void *[]){at});
    filter_invoke(panel.scale,tr,(void *[]){zoom});
}

// A tap on the button reaches tap() with the copy as its target.
static int filter_bind(void *go, void *button) {
    void *action = button ? il2cpp.object_new(k_action) : NULL;
    void *callback=FILTER_TAP_ADDRESS;
    if (!action || !callback) return 0;
    FIELD(action,f_method_ptr,void *) = callback;
    search_ui.assign(action,&FIELD(action,f_target,void *),go);
    FIELD(action,f_method,void *) = m_on_tap_help;
    filter_invoke(m_register_tap,button,(void *[]){action});
    return 1;
}

static void *filter_copy(void *original, void *parent, const char *name) {
    uint8_t no = 0;
    void *go = original ? filter_invoke(m_instantiate,NULL,(void *[]){original}) : NULL;
    void *tr = go ? filter_invoke(m_go_tr,go,NULL) : NULL;
    if (!tr) return NULL;
    filter_invoke(m_set_parent,tr,(void *[]){parent,&no});
    filter_invoke(m_set_name,go,(void *[]){il2cpp.string_new(name)});
    if (!filter_bind(go,filter_first(go,k_button))) {
        filter_invoke(panel.destroy,NULL,(void *[]){go});
        return NULL;
    }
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
    void *tmp=find_class("TMPro","TMP_Text");
    void *screen=find_class("UnityEngine","Screen");
    panel.pivot=find_method(k_rect,"set_pivot",1,NULL);
    panel.wrap=find_method(tmp,"set_enableWordWrapping",1,NULL);
    panel.alignment=find_method(tmp,"set_alignment",1,NULL);
    panel.font=find_method(tmp,"set_fontSize",1,NULL);
    panel.auto_size=find_method(tmp,"set_enableAutoSizing",1,NULL);
    panel.color=find_method(tmp,"set_color",1,NULL);
    panel.safe=find_method(screen,"get_safeArea",0,NULL);
    panel.screen_width=find_method(screen,"get_width",0,NULL);
    void *keyboard=find_class("UnityEngine","TouchScreenKeyboard");
    if (unboxed_bool(filter_invoke(find_method(keyboard,"get_isSupported",0,NULL),NULL,NULL))) {
        panel.keyboard_open=find_method(keyboard,"Open",8,NULL);
        panel.keyboard_text=find_method(keyboard,"get_text",0,NULL);
        panel.keyboard_status=find_method(keyboard,"get_status",0,NULL);
        panel.keyboard_active=find_method(keyboard,"set_active",1,NULL);
    }
    panel.result=find_method(panel.presenter,"get_Result",0,NULL);
    panel.size = find_method(k_rect,"set_sizeDelta",1,NULL);
    panel.pos = find_method(k_rect,"set_anchoredPosition",1,NULL);
    panel.get_pos = find_method(k_rect,"get_anchoredPosition",0,NULL);
    panel.get_size = find_method(k_rect,"get_sizeDelta",0,NULL);
    panel.scale = find_method(k_transform,"set_localScale",1,NULL);
    panel.destroy = find_method(k_object,"Destroy",1,NULL);
    if (!panel.presenter || !panel.canvas || !panel.show || !panel.result || !panel.size || !panel.pos ||
        !panel.scale || !panel.destroy || !panel.color || !search_ui.assign || !search_ui.target ||
        !search_ui.release || !search_ui.hold) {
        say("Filter: this player lacks a required Unity UI method");
        return 0;
    }
    panel.ready=1;
    return 1;
}

static void *filter_load(uint32_t *handle, const unsigned char *png, size_t length) {
    if (*handle) search_ui.release(*handle);
    *handle=0;
    uint8_t no=0;
    int side=2;
    void *tex=il2cpp.object_new(k_texture);
    if (!tex) return NULL;
    filter_invoke(m_tex_ctor,tex,(void *[]){&side,&side});
    void *bytes=il2cpp.array_new(k_byte,length);
    if (bytes) memcpy((uint8_t *)bytes+32,png,length);
    if (!bytes || !unboxed_bool(filter_invoke(m_load_image,NULL,(void *[]){tex,bytes,&no}))) {
        filter_invoke(panel.destroy,NULL,(void *[]){tex});
        return NULL;
    }
    *handle=search_ui.hold(tex,0);
    return tex;
}

static void filter_paint(void *image, int style) {
    if (!image) return;
    uint32_t *handle=panel.textures+style;
    void *tex=filter_object(*handle);
    if (!tex) tex=filter_load(handle,filter_skin[style].png,filter_skin[style].size);
    if (tex) filter_invoke(m_set_texture,image,(void *[]){tex});
}

static int filter_portrait(void *image, int index) {
    if (!image || !filter_faces[0] || index<0 || index>=FILTER_SIZE(filter_portraits)) return 0;
    uint32_t *handle=panel.portraits+index;
    void *tex=filter_object(*handle);
    if (!tex) {
        char path[sizeof filter_faces+20];
        snprintf(path,sizeof path,"%s/face-%d.png",filter_faces,filter_portraits[index]);
        FILE *f=fopen(path,"rb");
        if (!f) return 0;
        // 64x64 RGBA plus PNG framing. Never load full-size game resources here.
        unsigned char png[24576];
        size_t size=fread(png,1,sizeof png,f);
        fclose(f);
        if (size<32 || size==sizeof png || memcmp(png,"\x89PNG\r\n\x1a\n",8)) return 0;
        tex=filter_load(handle,png,size);
        if (!tex) return 0;
    }
    filter_invoke(m_set_texture,image,(void *[]){tex});
    return 1;
}

static void *filter_image(void *root) {
    uint8_t no=0;
    void *go=il2cpp.object_new(k_gameobject);
    filter_invoke(m_go_ctor,go,(void *[]){il2cpp.string_new("filter_surface")});
    void *raw=filter_invoke(m_add_component,go,(void *[]){type_of(k_rawimage)});
    void *tr=filter_invoke(m_go_tr,go,NULL);
    filter_invoke(m_set_parent,tr,(void *[]){root,&no});
    return raw;
}

static void *filter_go(void *component) {
    return component ? filter_invoke(m_component_go,component,NULL) : NULL;
}

// The frame of the game's Rates button, as an image under root. The game keeps
// that artwork in memory on every page, though Subquests has no such button on
// most of its tabs. NULL where it is not found: Bunker's frame is used then.
static void *filter_pill;
static void *filter_game_frame(void *root) {
    void *image=find_class("UnityEngine.UI","Image");
    Method *all=find_method(find_class("UnityEngine","Resources"),"FindObjectsOfTypeAll",1,"System.Type");
    void *kind=find_class("UnityEngine","Sprite");
    Method *sprite=find_method(image,"set_sprite",1,NULL), *type=find_method(image,"set_type",1,NULL);
    if (!all || !kind || !sprite || !type) return NULL;
    void *sprites=filter_invoke(all,NULL,(void *[]){type_of(kind)}), *frame=NULL;
    for (size_t i=0;!frame && i<array_length(sprites);i++)
        if (named(array_item(sprites,i),"parts_button_normal_sub")) frame=array_item(sprites,i);
    if (!frame) return NULL;
    uint8_t no=0;
    int sliced=1;
    void *go=il2cpp.object_new(k_gameobject);
    filter_invoke(m_go_ctor,go,(void *[]){il2cpp.string_new("filter_frame")});
    void *made=filter_invoke(m_add_component,go,(void *[]){type_of(image)});
    if (!made) return NULL;
    filter_invoke(m_set_parent,filter_invoke(m_go_tr,go,NULL),(void *[]){root,&no});
    filter_invoke(sprite,made,(void *[]){frame});
    filter_invoke(type,made,(void *[]){&sliced});
    return made;
}

// Beside the Subquests title: a copy of the header's own button, which keeps
// the native tap handler and press animation, under the game's frame of its
// Rates button or, where that is not found, Bunker's.
static int filter_make(FilterControl *cell, void *original, void *parent) {
    uint8_t no=0;
    void *go=filter_copy(original,parent,"bunker_filter");
    if (!go) return 0;
    void *root=filter_invoke(m_go_tr,go,NULL);
    void *texts=components(go,k_text);
    void *title=NULL;
    for (size_t i=0;i<array_length(texts);i++) {
        void *part=array_item(texts,i);
        if (named(filter_go(part),"button_title")) title=part;
    }
    if (!title) {
        filter_invoke(panel.destroy,NULL,(void *[]){go});
        return 0;
    }
    void *count=filter_invoke(m_child_count,root,NULL);
    int n=count ? FIELD(count,16,int) : 0;
    for (int j=0;j<n;j++) {
        void *child=filter_invoke(m_child,root,(void *[]){&j});
        if (child) filter_visible(filter_go(child),0);
    }
    cell->go=go;
    cell->fill=filter_image(root);
    cell->mark=filter_image(root);
    cell->symbol=filter_image(root);
    filter_visible(filter_go(cell->symbol),0);
    cell->text=title;
    void *tr=filter_invoke(m_component_tr,title,NULL);
    filter_invoke(m_set_parent,tr,(void *[]){root,&no});
    int last=n+1;
    filter_invoke(m_sibling,tr,(void *[]){&last});
    filter_visible(filter_go(title),1);
    filter_invoke(panel.wrap,title,(void *[]){&no});
    filter_invoke(panel.auto_size,title,(void *[]){&no});
    return 1;
}

static void filter_caption(FilterControl *c, const char *name, float x, float width, float font, int left, int dark) {
    float sand[]={.795f,.765f,.64f,1}, ink[]={.16f,.14f,.13f,1};
    int align=left ? 4097 : 4098;
    filter_text(c->text,name);
    filter_invoke(panel.alignment,c->text,(void *[]){&align});
    filter_invoke(panel.color,c->text,(void *[]){dark ? ink : sand});
    float base=20, zoom=font/base;
    filter_invoke(panel.font,c->text,(void *[]){&base});
    filter_place(filter_go(c->text),x,0,width/zoom,30,zoom);
}

// On Summons the opener is a copy of the game's Rates button, so its frame,
// lettering, size and press animation are the game's own. Collection is a
// button inside Rates: the copy loses every part that holds a button. It is a
// child of their row: it fades with the row and goes away with the summon
// screen. Its place is the one the game keeps for its Skills button, between
// the two. A summon with a promotion movie shows Skills there: the copy then
// stands under Collection or under Rates, clear of Mama's words, or left of
// Skills where Collection is hidden: filter_skills chooses.
static void *filter_rates(void **view) {
    *view=filter_ref(filter_screen(search_ui.summons),"_view");
    void *source=filter_go(filter_ref(*view,"_rateInfoButton"));
    return source ? filter_invoke(m_go_tr,source,NULL) : NULL;
}

static int filter_make_rates(FilterControl *cell) {
    void *view, *from=filter_rates(&view);
    void *source=from ? filter_go(from) : NULL;
    void *row=from ? filter_invoke(m_parent,from,NULL) : NULL;
    void *at=row ? filter_invoke(panel.get_pos,from,NULL) : NULL;
    if (!at) return 0;
    float right=FIELD(at,16,float), top=FIELD(at,20,float), width=118, height=39, gap=7.9f;
    void *size=filter_invoke(panel.get_size,from,NULL);
    if (size && FIELD(size,16,float)>0) width=FIELD(size,16,float), height=FIELD(size,20,float);
    float place[2]={right-width-gap,top};
    panel.view=NULL;
    void *movie=filter_ref(view,"_promotionMovieButton");
    void *slot=movie ? filter_invoke(m_component_tr,movie,NULL) : NULL;
    if (slot && filter_invoke(m_parent,slot,NULL)==row && (at=filter_invoke(panel.get_pos,slot,NULL))) {
        place[0]=FIELD(at,16,float);
        place[1]=FIELD(at,20,float);
        gap=right-width-place[0];
        panel.view=view;
    }
    for (int i=0;i<4;i++) memcpy(panel.places[i],place,sizeof place);
    panel.places[1][0]=panel.places[2][0]=panel.places[3][0]=place[0]-width-gap;
    // Collection hangs from the top right corner of Rates, and ends at the middle of its own holder.
    void *holder=filter_ref(view,"_collectionBonusButtonCanvasGroup");
    void *bonus=filter_ref(view,"_collectionBonusButton");
    void *hung=holder ? filter_invoke(panel.get_pos,filter_invoke(m_component_tr,holder,NULL),NULL) : NULL;
    void *inner=bonus ? filter_invoke(m_component_tr,bonus,NULL) : NULL;
    void *shift=inner ? filter_invoke(panel.get_pos,inner,NULL) : NULL;
    size=inner ? filter_invoke(panel.get_size,inner,NULL) : NULL;
    if (hung && shift && size) {
        // Under Collection, on its middle.
        panel.places[1][0]=right+FIELD(hung,16,float)+FIELD(shift,16,float)-(FIELD(size,16,float)-width)/2;
        panel.places[1][1]=top-height-gap;
        // Under Rates.
        panel.places[3][0]=right;
        panel.places[3][1]=top-height-gap;
    }
    panel.place=0;
    uint8_t no=0, yes=1;
    void *go=filter_invoke(m_instantiate,NULL,(void *[]){source});
    void *root=go ? filter_invoke(m_go_tr,go,NULL) : NULL;
    if (!root) return 0;
    filter_invoke(m_set_parent,root,(void *[]){row,&no});
    filter_invoke(m_set_name,go,(void *[]){il2cpp.string_new("bunker_filter")});
    void *title=NULL;
    void *count=filter_invoke(m_child_count,root,NULL);
    for (int i=0;i<(count ? FIELD(count,16,int) : 0);i++) {
        void *part=filter_go(filter_invoke(m_child,root,(void *[]){&i}));
        if (!part) continue;
        if (filter_first(part,k_button)) {
            filter_visible(part,0);
            filter_invoke(panel.destroy,NULL,(void *[]){part});
        } else if (!title) title=filter_first(part,k_text);
    }
    void *button=filter_invoke(m_get_component,go,(void *[]){type_of(k_button)});
    if (!title || !button || !filter_bind(go,button)) {
        filter_invoke(panel.destroy,NULL,(void *[]){go});
        return 0;
    }
    filter_invoke(panel.pos,root,(void *[]){place});
    // The game hides and disables Rates for some summons; the copy is always usable.
    filter_invoke(m_set_is_enable,button,(void *[]){&yes});
    void *group=find_class("UnityEngine","CanvasGroup");
    void *fade=group ? filter_invoke(m_get_component,go,(void *[]){type_of(group)}) : NULL;
    if (fade) {
        float full=1;
        filter_invoke(find_method(group,"set_alpha",1,NULL),fade,(void *[]){&full});
        filter_invoke(find_method(group,"set_interactable",1,NULL),fade,(void *[]){&yes});
        filter_invoke(find_method(group,"set_blocksRaycasts",1,NULL),fade,(void *[]){&yes});
    }
    cell->go=go;
    cell->text=title;
    cell->fill=cell->symbol=NULL;
    // Beside the lettering, so the badge shrinks with the button while it is pressed.
    cell->mark=filter_image(filter_invoke(m_parent,filter_invoke(m_component_tr,title,NULL),NULL));
    return 1;
}

// Every poll of the summon screen: keep the copy of Rates clear of the game's Skills button.
static void filter_row_place(void) {
    void *go=panel.in_row ? filter_object(panel.trigger) : NULL;
    if (!go) return;
    int place=filter_skills(panel.view);
    if (place==panel.place) return;
    panel.place=place;
    filter_invoke(panel.pos,filter_invoke(m_go_tr,go,NULL),(void *[]){panel.places[place]});
}

static void filter_trigger(void *header, int shown) {
    void *go=filter_object(panel.trigger);
    int active=search_ui.applied!=0;
    if (shown==panel.shown && panel.applied_mark==active && (go || !shown)) return;
    panel.shown=shown;
    panel.applied_mark=active;
    if (!shown) { filter_visible(go,0); return; }
    // A copy of Rates belongs to one summon screen, which the game may keep,
    // hidden, while another page shows. Vertical lists use the header.
    void *view, *rates=shown==FILTER_SUMMONS ? filter_rates(&view) : NULL;
    void *row=rates ? filter_invoke(m_parent,rates,NULL) : NULL;
    if (go && (panel.in_row ? filter_invoke(m_parent,filter_invoke(m_go_tr,go,NULL),NULL)!=row : row!=NULL)) {
        filter_invoke(panel.destroy,NULL,(void *[]){go});
        go=NULL;
    }
    void *notice=FIELD(header,f_notice,void *);
    if (!notice) return;
    void *tr=filter_invoke(m_component_tr,notice,NULL), *canvas=NULL;
    for (int i=0;tr && i<16;i++,tr=filter_invoke(m_parent,tr,NULL)) {
        void *parent=filter_go(tr);
        if (parent && filter_invoke(m_get_component,parent,(void *[]){type_of(panel.canvas)})) canvas=tr;
    }
    void *rect=canvas ? filter_invoke(m_rect,canvas,NULL) : NULL;
    if (!rect) return;
    float w=FIELD(rect,24,float), h=FIELD(rect,28,float);
    if (w<=0 || h<=0) return;
    if (!go) {
        if (panel.trigger) search_ui.release(panel.trigger);
        panel.trigger=0;
        panel.in_row=shown==FILTER_SUMMONS && filter_make_rates(&panel.opener);
        if (!panel.in_row && !filter_make(&panel.opener,filter_go(notice),canvas)) return;
        go=panel.opener.go;
        filter_pill=NULL;
        panel.trigger=search_ui.hold(go,0);
    }
    FilterControl *c=&panel.opener;
    if (panel.in_row) {
        filter_visible(filter_go(c->mark),active);
        if (active) {
            filter_place(filter_go(c->mark),48,12,19,19,1);
            filter_paint(c->mark,SKIN_BADGE);
        }
        filter_visible(go,1);
        filter_text(c->text,"Filter");
        return;
    }
    float unit=fminf(w/960,h/540);
    float inset=0;
    void *safe=filter_invoke(panel.safe,NULL,NULL);
    void *screen=filter_invoke(panel.screen_width,NULL,NULL);
    if (safe && screen && FIELD(screen,16,int)>0) {
        float safeWidth=FIELD(safe,24,float);
        if (safeWidth>0) inset=fmaxf(0,(1-safeWidth/FIELD(screen,16,int))*w*.5f);
    }
    // On wide phones the HUD extends ten units into the horizontal safe
    // margin. The base 16:9 and tablet layouts have no such margin.
    inset=fmaxf(0,inset-10*unit);
    int quests=shown!=FILTER_SUMMONS;
    int tablet=!quests && w*9<h*16;
    // Premium Shop has a longer title. Both shops leave room up to the
    // currency counter, in place of the level shown on Subquests.
    float x=quests ? inset+(shown==FILTER_QUESTS ? 252 : 324)*unit-w/2 : w/2-inset-153*unit;
    float y=h/2-(quests ? 31 : tablet ? 88.5f : 85)*unit;
    float width=quests ? 56 : tablet ? 84 : 78;
    float height=quests || tablet ? 28 : 26;
    // With the game's frame the button is the Summons one at two thirds its
    // size, and narrower, to fit between the title and the player's level.
    // Looked for again each time Subquests shows, until the game has loaded it.
    if (quests && !filter_pill && (filter_pill=filter_game_frame(filter_invoke(m_go_tr,go,NULL)))) {
        // Under the badge and the lettering, which filter_make put last.
        int first=0;
        filter_invoke(m_sibling,filter_invoke(m_component_tr,filter_pill,NULL),(void *[]){&first});
    }
    float pill=filter_pill ? 26/39.f : 0;
    if (pill) width=63, height=39*pill;
    filter_place(go,x,y,width,height,unit);
    filter_place(filter_go(c->fill),0,0,width,height,1);
    filter_visible(filter_go(c->fill),!pill);
    if (pill) filter_place(filter_go(filter_pill),0,0,width/pill,39,pill);
    else filter_paint(c->fill,SKIN_FRAME);
    filter_visible(filter_go(c->mark),active);
    if (active) {
        filter_place(filter_go(c->mark),width/2-8,8,14,14,1);
        filter_paint(c->mark,SKIN_BADGE);
    }
    filter_caption(c,"Filter",0,width,quests ? 13 : tablet ? 15 : 14.5f,0,0);
    if (pill) filter_caption(c,"Filter",0,width,17*pill,0,0);
    float paper[]={.902f,.886f,.816f,1};
    filter_invoke(panel.color,c->text,(void *[]){paper});
    filter_visible(go,1);
}

static char *filter_read_index(const char *path) {
    char *data=NULL;
    FILE *f=path[0] ? fopen(path,"rb") : NULL;
    if (!f) return NULL;
    if (!fseek(f,0,SEEK_END)) {
        long size=ftell(f);
        if (size>0 && size<8*1024*1024 && !fseek(f,0,SEEK_SET)) {
            data=malloc(size+1);
            if (data) {
                size_t n=fread(data,1,size,f);
                data[n]=0;
            }
        }
    }
    fclose(f);
    return data;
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

#include "filter_saved.h"

static int unity_filter_rows(int kind, void *items, int count, int restore) {
    void *manager=restore ? NULL : filter_invoke(search_ui.dialogs,NULL,NULL);
    if ((!restore && !manager) || !count) return 0;
    filter_free_rows();
    panel.rows=calloc(count,sizeof *panel.rows);
    if (!panel.rows) return 0;
    if (kind==FILTER_SUMMONS) {
        int tab=filter_number(array_item(items,0),"<GachaLabelType>k__BackingField");
        panel.tab=tab==CHAPTER_TAB || tab==EVENT_TAB ? tab : PREMIUM_TAB;
    } else panel.tab=kind==FILTER_QUESTS ? QUEST_TAB : kind==FILTER_SHOP ? SHOP_TAB : EXCHANGE_TAB;
    panel.total=count;
    panel.draft=panel.applied;
    panel.page=panel.draft.hero || panel.draft.weapon || panel.draft.series ? CHARACTERS : OFFERS;
    panel.offset=panel.available=panel.has_costumes=panel.has_dates=0;
    memset(panel.heroes,0,sizeof panel.heroes);
    memset(panel.series,0,sizeof panel.series);
    free(panel.index);
    panel.index=panel.tab==PREMIUM_TAB ? filter_read_index(filter_index_path) : NULL;
    char *dates=filter_read_index(filter_date_path);
    for (int i=0;i<count;i++) {
        FilterRow *r=panel.rows+i;
        int type;
        void *name=filter_row_data(kind,array_item(items,i),&r->id,&type);
        filter_utf8(name,r->key,sizeof r->key);
        filter_row_dates(r,dates,panel.tab);
        if (r->run_start) panel.has_dates=1;
        r->info=kind==FILTER_SUMMONS ? filter_run_title(r->key,r->id) : NULL;
        snprintf(r->name,sizeof r->name,"%s",r->info ? r->info->title : r->key);
        filter_lower(r->name);
        r->tags=filter_tags(panel.tab,r,type);
        if (kind==FILTER_EXCHANGE && filter_hidden_exchange[i]) r->tags|=EXCHANGE_HIDDEN;
        r->costumes=r->info ? r->info->costumes : NULL;
        if (panel.tab==PREMIUM_TAB && panel.index && strcmp(r->key,"bunker_all")) {
            char id[550];
            int len=snprintf(id,sizeof id,"\"%d:%s\":[",r->id,r->key);
            char *hit=strstr(panel.index,id);
            if (hit) r->costumes=hit+len;
        }
        panel.available|=r->tags;
        for (const char *p=r->costumes;p && isdigit((unsigned char)*p);) {
            char *end;
            long id=strtol(p,&end,10);
            for (int j=0;j<FILTER_SIZE(filter_traits);j++) {
                const FilterTrait *trait=&filter_traits[j];
                if (trait->id!=id) continue;
                panel.heroes[trait->hero]=panel.series[trait->series]=1;
                panel.has_costumes=1;
                break;
            }
            if (*end!=',') break;
            p=end+1;
        }
    }
    free(dates);
    filter_read_details();
    filter_preferences(restore);
    FilterChoice *c=&panel.draft;
    if (!panel.calendar) {
        c->soon=0;
        if (c->sort==ORDER_END) c->sort=c->reverse=0;
    }
    if (!panel.live) c->extra=0;
    if (restore) {
        int indices[FILTER_MAX];
        int len=filter_indices(c,panel.tab,panel.rows,count,indices);
        // A saved Exchange search may only match tabs hidden by the sources.
        // Restore the remaining tabs without overwriting the saved search.
        if (!len && panel.tab==EXCHANGE_TAB && (panel.available&EXCHANGE_HIDDEN)) {
            *c=(FilterChoice){0};
            len=filter_indices(c,panel.tab,panel.rows,count,indices);
        }
        // A different calendar week may have no matches. Leave the full list usable.
        if (!len) return 0;
        panel.applied=*c;
        if (len!=count) return 1;
        for (int i=0;i<count;i++) if (indices[i]!=i) return 1;
        return 0;
    }
    int size=1;
    uint8_t outside=0;
    panel.waiting=25;
    static const char *const titles[]={"Filter Subquests","Filter Summons","Event Summons","Chapter Summons",
                                       "Filter Premium Shop","Filter Exchange"};
    filter_invoke(panel.show,manager,(void *[]){&size,il2cpp.string_new(titles[panel.tab]),il2cpp.string_new(" "),
                                               il2cpp.string_new("OK"),il2cpp.string_new("Cancel"),&outside});
    return 0;
}

// Coordinates match the 432-unit content area of the Android filter.
// Reuse controls across tabs so the dialog owns their lifetime and animation.
static void filter_cell(enum FilterAction action, int value, const char *name, float left, float y,
                        float width, float height, int fill, int icon, int centered) {
    if (panel.used>=FILTER_BUTTONS) return;
    FilterControl *c=panel.controls+panel.used++;
    float u=panel.scale_ui;
    if (!c->go && !filter_make(c,filter_go(panel.notice),panel.parent)) return;
    c->action=action;
    c->value=value;
    filter_visible(c->go,1);
    filter_place(c->go,(left+width*.5f-216)*u,(y+21)*u,width,height,u);
    filter_place(filter_go(c->fill),0,0,width,fill==SKIN_CLEAR ? height : height-1,1);
    filter_paint(c->fill,fill);
    filter_visible(filter_go(c->mark),icon>=0);
    if (icon>=0) {
        float side=icon==SKIN_SEARCH ? 16 : 24;
        filter_place(filter_go(c->mark),17-width*.5f,0,side,side,1);
        filter_paint(c->mark,icon);
    }
    int portrait=action==HERO && value>0 && filter_portrait(c->symbol,value-1);
    int extra=action==WEAPON;
    filter_visible(filter_go(c->symbol),extra || portrait);
    if (portrait) {
        filter_place(filter_go(c->symbol),44-width*.5f,0,28,28,1);
    } else if (extra) {
        int bit=0;
        while ((1<<bit)<value) bit++;
        filter_place(filter_go(c->symbol),44-width*.5f,0,24,24,1);
        filter_paint(c->symbol,SKIN_WEAPON1+bit-1);
    }
    float inset=action==WEAPON || portrait ? 61 : icon<0 ? 11 : 34;
    float space=width-(centered ? 12 : inset+2);
    float font=fill==SKIN_FRAME ? 16 : 14;
    if (*name) font=fminf(font,space*1.9f/strlen(name));
    filter_caption(c,name,centered ? 0 : (inset-2)*.5f,space,font,!centered,fill==SKIN_BAR || fill==SKIN_TAB1 ||
                   fill==SKIN_TABLEFT1 || fill==SKIN_TABRIGHT1);
}

static void filter_group(const char *name, float y, enum FilterAction clear, int mask, int bits) {
    filter_cell(NONE,0,name,0,y,432,27,SKIN_BAR,-1,0);
    if (clear!=NONE)
        filter_cell(clear,mask,"All",355,y,77,27,SKIN_BAR,bits&mask ? SKIN_CHECK0 : SKIN_CHECK1,0);
}

static void filter_check(enum FilterAction action, int value, const char *label, int on,
                         float x, float y, float width) {
    int radio=action==SORT_BY || action==DESCENDING || action==DATE_SOURCE || action==HERO || action==FAMILY;
    int icon=radio ? (on ? SKIN_RADIO1 : SKIN_RADIO0) : (on ? SKIN_CHECK1 : SKIN_CHECK0);
    filter_cell(action,value,label,x,y,width,32,SKIN_CLEAR,icon,0);
}

typedef struct { int bit; const char *label; } FilterTag;

static float filter_group_tags(const char *name, const FilterTag *tags, int columns, float y, float step) {
    int mask=0, n=0;
    for (const FilterTag *t=tags;t->bit;t++) mask|=t->bit;
    if (!(panel.available&mask)) return y;
    filter_group(name,y,CLEAR_TAG,mask,panel.draft.tags);
    float width=432.f/columns;
    float left=0;
    for (const FilterTag *t=tags;t->bit;t++) {
        if (!(t->bit&panel.available)) continue;
        if (!(n%columns)) left=0;
        float span=width;
        // Match GameFilter.options when all four cost choices share a row.
        if (panel.tab==PREMIUM_TAB && columns==4 && (panel.available&mask)==mask)
            span*=t->bit==2 ? 1.14f : t->bit==256 ? 1.f : .93f;
        filter_check(TAG,t->bit,t->label,panel.draft.tags&t->bit,left,y-39-n/columns*step,span);
        left+=span;
        n++;
    }
    return y-49-step*((n+columns-1)/columns);
}

#define FILTER_END {0,NULL}
static void filter_offers(void) {
    static const FilterTag cost[]={{1,"Free"},{128,"Gems"},{2,"Paid Gems"},{256,"Tickets"},FILTER_END};
    static const FilterTag format[]={{4,"Multi-Step"},{64,"Guaranteed"},FILTER_END};
    static const FilterTag campaign[]={{8,"Crossover"},{16,"Festival"},{32,"Anniversary"},{512,"Elemental"},FILTER_END};
    static const FilterTag quests[]={{2,"Record"},{4,"Variation"},{1,"Daily"},{256,"Guerrilla"},
        {128,"Character"},{8,"Abyss Towers"},{16,"Fate Board"},{32,"Dungeon"},{64,"Other"},FILTER_END};
    static const FilterTag event[]={{512,"Once per Day"},{1024,"Crossover"},{2048,"Anniversary"},FILTER_END};
    static const FilterTag shops[]={{1,"Gems"},{2,"Packs"},{4,"Missions"},{8,"Mama's Choice"},
        {16,"Monthly Pass"},{32,"Other"},FILTER_END};
    static const FilterTag exchanges[]={{2,"Medals"},{4,"Rare Medals"},{8,"Arena"},{16,"Event"},
        {32,"Shards"},{64,"Subjugation"},{128,"Mama Points"},{1,"Other"},FILTER_END};
    static const FilterTag refresh[]={{512,"Daily"},{1024,"Weekly"},{2048,"Monthly"},{256,"No Refresh"},FILTER_END};
    static const FilterTag series[]={{1,"Blazing"},{2,"Cascading"},{4,"Tempestuous"},{8,"Aurora"},
        {16,"Gloomy"},{32,"Crossover"},FILTER_END};
    static const FilterTag tier[]={{64,"Standard"},{128,"Bronze"},{256,"Silver"},{512,"Gold"},FILTER_END};
    static const FilterTag volume[]={{1024,"Vol. 1"},{2048,"Vol. 2"},{4096,"Vol. 3"},FILTER_END};
    static const FilterTag story[]={{1,"The Girl and the Monster"},{16,"Dark Memories"},{2,"The Sun"},
        {4,"The Moon"},{8,"The People and the World"},FILTER_END};
    float y=119;
    if (panel.tab==PREMIUM_TAB) {
        y=filter_group_tags("Cost",cost,4,y,37);
        y=filter_group_tags("Summon Type",format,2,y,37);
        filter_group_tags("Campaign",campaign,2,y,37);
    } else if (panel.tab==QUEST_TAB) {
        y=filter_group_tags("Quest Type",quests,3,y,37);
        filter_group_tags("Campaign",event,2,y,37);
    } else if (panel.tab==SHOP_TAB || panel.tab==EXCHANGE_TAB) {
        if (panel.tab==SHOP_TAB) y=filter_group_tags("Shop Type",shops,3,y,37);
        else y=filter_group_tags("Exchange Type",exchanges,3,y,37);
        filter_group_tags("Refresh",refresh,2,y,37);
    } else if (panel.tab==EVENT_TAB) {
        y=filter_group_tags("Event Series",series,3,y,37);
        y=filter_group_tags("Summon Tier",tier,4,y,37);
        filter_group_tags("Volume",volume,3,y,37);
    } else {
        int arc=panel.available&31;
        const char *heading="Chapter";
        if (arc && !(arc&(arc-1)) && (panel.available&131040)) {
            for (const FilterTag *t=story;t->bit;t++) if (arc==t->bit) heading=t->label;
        } else y=filter_group_tags("Story",story,2,y,31);
        FilterTag chapters[13]={0};
        for (int i=0;i<panel.total;i++) {
            int bit=panel.rows[i].tags&131040;
            for (int j=0;j<12;j++) if (bit==(32<<j))
                chapters[j]=(FilterTag){bit,panel.rows[i].info ? panel.rows[i].info->title : panel.rows[i].key};
        }
        int count=0;
        for (int i=0;i<12;i++) if (chapters[i].bit) chapters[count++]=chapters[i];
        chapters[count]=(FilterTag)FILTER_END;
        filter_group_tags(heading,chapters,y<80 ? 3 : 2,y,32);
    }
}
#undef FILTER_END

static void filter_selector(int page, const char *title, const char *value, float y) {
    filter_cell(PAGE,page,title,0,y,432,47,SKIN_PICKER,-1,0);
    // Both halves open the same picker, including the text of the current choice.
    filter_cell(PAGE,page,value,170,y,230,44,SKIN_CLEAR,-1,1);
    FilterControl *selected=panel.controls+panel.used-1;
    int right=4100; // TextAlignmentOptions.Right
    filter_invoke(panel.alignment,selected->text,(void *[]){&right});
}

static void filter_characters(void) {
    FilterChoice *d=&panel.draft;
    static const char *const weapons[]={"1H Sword","2H Sword","Gun","Staff","Spear","Fists"};
    static const int type[]={1,3,6,5,2,4};
    filter_group("Preferred Weapon",119,CLEAR_WEAPON,126,d->weapon);
    for (int i=0;i<6;i++) {
        int bit=1<<type[i];
        filter_check(WEAPON,bit,weapons[i],d->weapon&bit,144*(i%3),73-48*(i/3),144);
    }
    filter_selector(HEROES,"Character",d->hero ? filter_heroes[d->hero-1] : "All",-40);
    filter_selector(SERIES,"Costume Series",d->series ? filter_series[d->series-1] : "All",-98);
}

#include "filter_more.h"

static void filter_order(void) {
    FilterChoice *d=&panel.draft;
    int date=d->sort==ORDER_DATE;
    float width=432.f/(2+panel.has_dates+panel.calendar);
    filter_group("Display Order",119,NONE,0,0);
    filter_check(SORT_BY,ORDER_GAME,"Game Order",d->sort==ORDER_GAME,0,77,width);
    filter_check(SORT_BY,ORDER_NAME,"Name",d->sort==ORDER_NAME,width,77,width);
    if (panel.has_dates) filter_check(SORT_BY,ORDER_DATE,"Date Added",date,2*width,77,width);
    if (panel.calendar) filter_check(SORT_BY,ORDER_END,"Ending Soon",d->sort==ORDER_END,432-width,77,width);
    filter_group("Ascending/Descending",40,NONE,0,0);
    filter_check(DESCENDING,0,date ? "Oldest First" : d->sort==ORDER_END ? "Soonest First" : "Asc.",!d->reverse,0,4,216);
    filter_check(DESCENDING,1,date ? "Newest First" : d->sort==ORDER_END ? "Latest First" : "Desc.",d->reverse,216,4,216);
    if (panel.has_dates) {
        char year[12]="Any";
        if (d->year) snprintf(year,sizeof year,"%d",d->year);
        const char *months[]={"Any","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
        filter_group("Date source",-33,NONE,0,0);
        filter_check(DATE_SOURCE,0,"Original release",!d->this_run,0,-68,216);
        filter_check(DATE_SOURCE,1,"This run",d->this_run,216,-68,216);
        filter_link(DATES,"Year",year,0,-113,d->year);
        filter_link(DATES,"Month",months[d->month],222,-113,d->month);
    }
}

static void filter_picker(void) {
    int hero=panel.page==HEROES;
    int n=hero ? FILTER_SIZE(filter_heroes) : FILTER_SIZE(filter_series);
    int selected=hero ? panel.draft.hero : panel.draft.series;
    int found=0;
    filter_group(hero ? "Character" : "Costume Series",119,NONE,0,0);
    for (int j=0;j<=n;j++) {
        if (j && !(hero ? panel.heroes[j-1] : panel.series[j-1])) continue;
        int i=found++-panel.offset;
        if (i<0 || i>=18) continue;
        const char *label=j ? (hero ? filter_heroes[j-1] : filter_series[j-1]) : "All";
        filter_check(hero ? HERO : FAMILY,j,label,j==selected,144*(i%3),82-34*(i/3),144);
    }
    if (panel.offset) filter_cell(PREVIOUS,0,"Prev",0,-130,104,30,SKIN_FRAME,-1,1);
    if (found>panel.offset+18) filter_cell(NEXT,0,"Next",328,-130,104,30,SKIN_FRAME,-1,1);
    filter_cell(PAGE,CHARACTERS,"Back",164,-130,104,30,SKIN_FRAME,-1,1);
}

static void filter_keyboard(void) {
    static const char *const lines[]={"1234567890","qwertyuiop","asdfghjkl","zxcvbnm"};
    for (int r=0;r<4;r++) {
        int n=(int)strlen(lines[r]);
        for (int i=0;i<n;i++) {
            char letter[]={lines[r][i],0};
            filter_cell(LETTER,letter[0],letter,216-21*n+i*42,100-48*r,40,42,SKIN_TAB0,-1,1);
        }
    }
    filter_cell(LETTER,' ',"Space",8,-110,130,36,SKIN_FRAME,-1,1);
    filter_cell(LETTER,-1,"Erase",151,-110,130,36,SKIN_FRAME,-1,1);
    filter_cell(PAGE,OFFERS,"Done",294,-110,130,36,SKIN_FRAME,-1,1);
}

static void filter_tab(int page, const char *name, float left, float width, int selected, int marked) {
    int fill=page==OFFERS ? (selected ? SKIN_TABLEFT1 : SKIN_TABLEFT0) :
             page==LIST ? (selected ? SKIN_TABRIGHT1 : SKIN_TABRIGHT0) :
             selected ? SKIN_TAB1 : SKIN_TAB0;
    filter_cell(PAGE,page,name,left,159,width,29,fill,-1,1);
    if (!marked) return;
    FilterControl *c=panel.controls+panel.used-1;
    // Five tabs leave less than 87 units each. Reserve the trailing edge
    // for the selection diamond, especially on the Characters tab.
    if (width<100 && page==CHARACTERS)
        filter_caption(c,name,-5,width-20,11.5f,0,selected);
    filter_place(filter_go(c->mark),width*.5f-(width<100 && page!=LIST ? 9 : 15),0,9,9,1);
    filter_paint(c->mark,selected ? SKIN_DOT1 : SKIN_DOT0);
    filter_visible(filter_go(c->mark),1);
}

static void filter_render(void) {
    char label[88];
    int indices[FILTER_MAX];
    panel.matches=filter_indices(&panel.draft,panel.tab,panel.rows,panel.total,indices);
    panel.used=0;
    int tab=panel.page==HEROES || panel.page==SERIES ? CHARACTERS : panel.page;
    if (tab==DATES) tab=SORTING;
    if (tab==RANGES) tab=MORE;
    int third=panel.tab==PREMIUM_TAB && panel.has_costumes;
    float width=432.f/(3+third+panel.live);
    FilterChoice *d=&panel.draft;
    filter_tab(OFFERS,panel.tab==PREMIUM_TAB ? "Banners" : "Filter",0,width,tab==OFFERS,d->tags);
    if (third) filter_tab(CHARACTERS,"Characters",width,width,tab==CHARACTERS,
                         d->hero || d->series || d->weapon);
    if (panel.live) filter_tab(MORE,"More",432-3*width,width,tab==MORE,d->extra || d->soon);
    filter_tab(SORTING,"Sort",432-2*width,width,tab==SORTING,d->sort || d->reverse || d->year || d->month || d->this_run);
    filter_tab(LIST,"Results",432-width,width,tab==LIST,d->pinned);
    switch (panel.page) {
        case CHARACTERS: filter_characters(); break;
        case SORTING: filter_order(); break;
        case MORE: case RANGES: filter_more(); break;
        case DATES: filter_dates(); break;
        case LIST: filter_preview(indices); break;
        case HEROES: case SERIES: filter_picker(); break;
        case SEARCH: filter_keyboard(); break;
        default: filter_offers(); break;
    }
    static const char *const hints[]={"Quest, reward or ID","Banner, character or ID","Event, reward or ID","Story, reward or ID",
                                      "Shop, item or ID","Exchange, item or ID"};
    const char *query=panel.draft.query;
    filter_cell(PAGE,SEARCH,*query ? query : hints[panel.tab],0,-177,241,31,SKIN_FIELD,SKIN_SEARCH,0);
    snprintf(label,sizeof label,"%d / %d",panel.matches,panel.total);
    filter_cell(NONE,0,label,241,-177,91,31,SKIN_CLEAR,-1,1);
    filter_cell(RESET,0,"Reset",332,-177,100,31,SKIN_FRAME,-1,1);
    for (int i=panel.used;i<FILTER_BUTTONS;i++) filter_visible(panel.controls[i].go,0);
    uint8_t enabled=panel.matches!=0;
    void *ok=filter_ref(panel.frame,"_okButton");
    if (ok) filter_invoke(m_set_is_enable,ok,(void *[]){&enabled});
}

// Mobile uses the OS keyboard. The on-screen keys remain usable with a
// mouse or controller on players that strip TouchScreenKeyboard.
static int filter_input(void) {
    if (!panel.keyboard_open || !panel.keyboard_status || !panel.keyboard_text) return 0;
    if (panel.keyboard) return 1;
    int type=0, limit=sizeof panel.draft.query-1;
    uint8_t no=0;
    void *keyboard=filter_invoke(panel.keyboard_open,NULL,(void *[]){
        il2cpp.string_new(panel.draft.query),&type,&no,&no,&no,&no,il2cpp.string_new("Search"),&limit});
    if (!keyboard) return 0;
    memcpy(panel.previous_query,panel.draft.query,sizeof panel.previous_query);
    panel.keyboard=search_ui.hold(keyboard,0);
    return panel.keyboard!=0;
}

static void filter_input_tick(int close) {
    if (!panel.keyboard) return;
    void *k=search_ui.target(panel.keyboard);
    void *state=k ? filter_invoke(panel.keyboard_status,k,NULL) : NULL;
    int status=state ? FIELD(state,16,int) : 2;
    if (!close && k) {
        char query[sizeof panel.draft.query]={0};
        if (status==2) memcpy(query,panel.previous_query,sizeof query);
        else filter_utf8(filter_invoke(panel.keyboard_text,k,NULL),query,sizeof query);
        if (strcmp(query,panel.draft.query)) {
            memcpy(panel.draft.query,query,sizeof query);
            filter_render();
        }
    }
    if (status || close) {
        uint8_t no=0;
        if (k && !status) filter_invoke(panel.keyboard_active,k,(void *[]){&no});
        search_ui.release(panel.keyboard);
        panel.keyboard=0;
    }
}

static void filter_select(FilterControl c) {
    FilterChoice *d=&panel.draft;
    int v=c.value;
    switch (c.action) {
        case PAGE:
            if (v==SEARCH && filter_input()) return;
            panel.page=v;
            panel.offset=0;
            break;
        case TAG: d->tags^=v; break;
        case EXTRA: d->extra^=1u<<v; break;
        case SOON: d->soon=!d->soon; break;
        case PIN: filter_pin(panel.rows+v); break;
        case PINNED: d->pinned=!d->pinned; panel.offset=0; break;
        case LIST_MOVE: panel.offset+=v; break;
        case YEAR: d->year=d->year==v ? 0 : v; break;
        case MONTH: d->month=d->month==v ? 0 : v; break;
        case WEAPON: d->weapon^=v; break;
        case SORT_BY:
            if (d->sort!=v && (v>=ORDER_DATE || d->sort>=ORDER_DATE)) d->reverse=v==ORDER_DATE;
            d->sort=v;
            break;
        case DESCENDING: d->reverse=v; break;
        case DATE_SOURCE: d->this_run=v; break;
        case CLEAR_TAG: d->tags&=~v; break;
        case CLEAR_WEAPON: d->weapon=0; break;
        case HERO: d->hero=v; panel.page=CHARACTERS; break;
        case FAMILY: d->series=v; panel.page=CHARACTERS; break;
        case PREVIOUS: panel.offset-=18; break;
        case NEXT: panel.offset+=18; break;
        case RESET:
            *d=(FilterChoice){0};
            if (panel.page==HEROES || panel.page==SERIES) panel.page=CHARACTERS;
            break;
        case LETTER: {
            size_t n=strlen(d->query);
            if (v<0) { if (n) d->query[n-1]=0; }
            else if (n+1<sizeof d->query) { d->query[n]=(char)v; d->query[n+1]=0; }
            break;
        }
        default: return;
    }
    filter_render();
}

static int unity_filter_tap(void *target) {
    if (!target || !search_ui.object_class || search_ui.object_class(target)!=k_gameobject) return 0;
    if (target==filter_object(panel.trigger) && !panel.dialog && !panel.waiting) panel.open=1;
    else if (filter_object(panel.dialog)) {
        for (int i=0;i<panel.used;i++) if (panel.controls[i].go==target) {
            filter_select(panel.controls[i]);
            break;
        }
    }
    return 1;
}

static int filter_dialog(void *presenter) {
    void *view=filter_ref(presenter,"_view");
    void *parent=filter_ref(view,"_dialogContent");
    void *frame=filter_ref(presenter,"_frame");
    if (!parent || !frame || !panel.notice) return 0;
    void *size=filter_invoke(m_rect,parent,NULL);
    float width=size ? FIELD(size,24,float) : 0;
    if (width<=0) return 0;
    panel.frame=frame;
    panel.parent=parent;
    panel.scale_ui=width/432.f;
    filter_text(filter_ref(view,"_message"),"");
    filter_text(filter_ref(frame,"_okButtonText"),"OK");
    filter_text(filter_ref(frame,"_cancelButtonText"),"Cancel");
    void *surface=filter_image(parent);
    filter_paint(surface,SKIN_BODY);
    filter_place(filter_go(surface),0,10*panel.scale_ui,475,385,panel.scale_ui);
    memset(panel.controls,0,sizeof panel.controls);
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
    if (panel.keyboard) filter_input_tick(shown || panel.generation!=search_ui.generation || !filter_object(panel.dialog));
    if (panel.generation!=search_ui.generation) {
        if (panel.dialog) search_ui.release(panel.dialog);
        panel.generation=search_ui.generation;
        panel.dialog=panel.open=panel.waiting=0;
        panel.applied=(FilterChoice){0};
        filter_free_rows();
        free(panel.index); panel.index=NULL;
        if (panel.trigger) {
            void *old=filter_object(panel.trigger);
            if (old) filter_invoke(panel.destroy,NULL,(void *[]){old});
            search_ui.release(panel.trigger);
            panel.trigger=0;
        }
        panel.shown=0;
    }
    panel.notice=FIELD(header,f_notice,void *);
    // Keep the opener under our modal scrim. The underlying page still
    // reports shown=0, so taps and list changes stay blocked until close.
    if (shown || !(panel.waiting || filter_object(panel.dialog))) filter_trigger(header,shown);
    if (shown==FILTER_SUMMONS) filter_row_place();
    if (panel.waiting) {
        --panel.waiting;
        void *dialog=filter_screen(panel.presenter);
        if (dialog && filter_dialog(dialog)) panel.waiting=0;
    } else if (panel.dialog && shown) {
        void *dialog=filter_object(panel.dialog);
        if (dialog && filter_active(dialog)) return 0;
        void *presenter=search_ui.target(panel.dialog);
        int accepted=presenter && unboxed_bool(filter_invoke(panel.result,presenter,NULL));
        search_ui.release(panel.dialog);
        panel.dialog=0;
        if (accepted && panel.matches) {
            panel.applied=panel.draft;
            filter_save_preferences();
            return -2;
        }
    } else if (panel.open && shown) {
        panel.open=0;
        return -1;
    }
    return 0;
}
