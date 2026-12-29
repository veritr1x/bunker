// Mirror Info at the bottom right of the summon title.
static struct {
    uint32_t info, button;
    int tab, id, on;
} heart;

static void favorite_reset(void) {
    void *go=select_target(heart.button);
    if (go) filter_invoke(m_set_active,go,(void *[]){&(uint8_t){0}});
    if (heart.info) search_ui.release(heart.info);
    if (heart.button) search_ui.release(heart.button);
    memset(&heart,0,sizeof heart);
}

static void *favorite_make(void *info) {
    void *from=filter_invoke(m_component_tr,info,NULL);
    void *parent=from ? filter_invoke(m_parent,from,NULL) : NULL;
    if (!parent || !select_setup()) return NULL;
    // The game alternates between two headers when turning the page.
    void *existing=child_named(parent,"bunker_favorite");
    if (existing) return filter_invoke(m_component_go,existing,NULL);
    void *at=filter_invoke(select_box.position,from,NULL);
    if (!at) return NULL;
    float right[]={FIELD(at,16,float)+398,FIELD(at,20,float)};
    void *source=filter_invoke(m_component_go,info,NULL);
    void *go=source ? filter_invoke(m_instantiate,NULL,(void *[]){source}) : NULL;
    void *tr=go ? filter_invoke(m_go_tr,go,NULL) : NULL;
    if (!tr) return NULL;
    uint8_t no=0, yes=1;
    filter_invoke(m_set_active,go,(void *[]){&no});
    filter_invoke(m_set_parent,tr,(void *[]){parent,&no});
    void *button=filter_invoke(m_get_component,go,(void *[]){type_of(k_button)});
    void *contents=filter_ref(button,"_targetScaleRectTransform");
    void *icon=contents ? child_named(contents,"dark_image_standard") : NULL;
    void *texts=components(go,k_text);
    void *label=array_length(texts) ? array_item(texts,0) : NULL;
    if (!icon || !label || !filter_bind(go,button)) {
        filter_invoke(find_method(k_object,"Destroy",1,NULL),NULL,(void *[]){go});
        return NULL;
    }
    filter_invoke(m_set_name,go,(void *[]){il2cpp.string_new("bunker_favorite")});
    filter_invoke(select_box.set_position,tr,(void *[]){right});
    // The right-anchored date strip normally extends to the frame. Reserve
    // the same 50 units as Info, keeping the full date between both buttons.
    void *term=child_named(parent,"term");
    void *pos=term ? filter_invoke(select_box.position,term,NULL) : NULL;
    if (pos) {
        float inset[]={FIELD(pos,16,float)-50,FIELD(pos,20,float)};
        float scale[]={340.f/390,340.f/390,1};
        filter_invoke(find_method(k_transform,"set_localScale",1,NULL),term,(void *[]){scale});
        filter_invoke(select_box.set_position,term,(void *[]){inset});
    }
    filter_invoke(m_set_active,filter_invoke(m_component_go,icon,NULL),(void *[]){&no});
    filter_invoke(m_set_active,filter_invoke(m_component_go,label,NULL),(void *[]){&yes});
    filter_invoke(m_set_is_enable,button,(void *[]){&yes});
    return go;
}

static int favorite_value(int tab, int id, int toggle) {
#ifdef __ANDROID__
    jclass cls=NULL;
    JNIEnv *env=bunker_filter_env(&cls);
    if (!env || !cls || !search_ui.favorite) return -1;
    int value=(*env)->CallStaticIntMethod(env,cls,search_ui.favorite,search_ui.generation,tab,id,(jboolean)toggle);
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); return -1; }
    return value;
#else
    return filter_banner_favorite(tab,id,toggle);
#endif
}

static void favorite_show(void *go, int tab, int id, int toggle) {
    int on=favorite_value(tab,id,toggle);
    uint8_t show=on>=0;
    if (show) {
        if (toggle && on!=heart.on) search_ui.reorder=1;
        heart.on=on;
        void *texts=components(go,k_text);
        if (array_length(texts)) filter_invoke(m_set_text,array_item(texts,0),(void *[]){
            il2cpp.string_new(on ? "<size=26><color=#ffafa0>♥</color></size>" : "<size=26>♡</size>")});
    }
    filter_invoke(m_set_active,go,(void *[]){&show});
    heart.tab=tab;
    heart.id=show ? id : 0;
}

// Use the selected DataGacha, never the unfiltered position or the artwork.
// A tap during a snap must not change the next summon's favorite.
static void favorite_tick(void *page, int shown) {
    void *row=shown && !filter_io.request && !filter_io.restore ? filter_ref(page,"_selectedGacha") : NULL;
    int id=filter_summon_id(row);
    void *info=id>0 ? filter_ref(filter_ref(page,"_currentGachaAppealContent"),"_gachaDetailButton") : NULL;
    if (!info) { if (heart.button) favorite_reset(); return; }
    void *go=select_target(heart.button);
    if (!go || info!=select_target(heart.info)) {
        favorite_reset();
        go=favorite_make(info);
        if (!go) return;
        heart.info=search_ui.hold(info,0);
        heart.button=search_ui.hold(go,0);
    }
    int tab=filter_number(row,"<GachaLabelType>k__BackingField");
    if (id!=heart.id || tab!=heart.tab) favorite_show(go,tab,id,0);
}

static int favorite_tap(void *target) {
    if (!target || target!=select_target(heart.button)) return 0;
    void *page=select_target(search_ui.page);
    if (!heart.id || !filter_active(page) || filter_io.request) return 1;
    void *row=filter_ref(page,"_selectedGacha");
    if (filter_summon_id(row)==heart.id && filter_number(row,"<GachaLabelType>k__BackingField")==heart.tab)
        favorite_show(target,heart.tab,heart.id,1);
    return 1;
}
