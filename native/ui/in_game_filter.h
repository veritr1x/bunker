// Run on Unity's thread after Update. The Android view uses JNI. Other
// players render their controls directly in the game's canvas.
#include <time.h>
#ifdef __ANDROID__
#include <jni.h>
extern JNIEnv *bunker_filter_env(jclass *filter);
#endif

// Page kinds cross the JNI boundary. The three vertical lists all use
// DarkTab's original indices, even after the visible order changes.
enum { FILTER_SUMMONS=1, FILTER_QUESTS, FILTER_SHOP, FILTER_EXCHANGE };
#define FILTER_MAX 2048
static uint8_t filter_hidden_exchange[FILTER_MAX];

static struct {
    void *(*object_class)(void *);
    const char *(*class_name)(void *);
    Method *dialogs, *dialog_open, *find, *active, *snap, *select, *scroll, *change;
    void *summons, *quests, *shop, *exchange;
    Method *find_go;
    void *(*element_class)(void *);
    void (*assign)(void *, void **, void *);
    uint32_t (*hold)(void *, int);
    void *(*target)(uint32_t);
    void (*release)(uint32_t);
    uint32_t full, page;
    int applied, shop_refresh, order[2048];
    int64_t finish_quest, check_title;
    int quest_index, quest_matches, repair_rows;
    Method *refresh, *rebuild, *normalized_position, *recycle_scroll;
#ifdef __ANDROID__
    jmethodID poll, results, selection, favorite;
#endif
    uintptr_t identity;
    int generation, last_kind, reorder;
    int64_t next;
    int ready;
} search_ui;

static void *filter_invoke(Method *m, void *obj, void **args) {
    void *exception = NULL;
    if (!m || !m->pointer) return NULL;
    void *value = il2cpp.runtime_invoke(m, obj, args, &exception);
    return exception ? NULL : value;
}

static void *filter_field(void *obj, const char *name) {
    size_t offset;
    if (!obj || find_offset(search_ui.object_class(obj), name, &offset)) return NULL;
    return (uint8_t *)obj + offset;
}

static void *filter_ref(void *obj, const char *name) {
    void **p = filter_field(obj, name);
    return p ? *p : NULL;
}

static int filter_number(void *obj, const char *name) {
    int32_t *p = filter_field(obj, name);
    return p ? *p : 0;
}

static void *filter_array(void *list, int *count) {
    *count = 0;
    if (!list) return NULL;
    const char *name = search_ui.class_name(search_ui.object_class(list));
    void *items = name && strstr(name, "[]") ? list : filter_ref(list, "_items");
    if (!items || array_length(items) > 8192) return NULL;
    int n = items == list ? (int)array_length(items) : filter_number(list, "_size");
    if (n < 1 || n > 2048 || n > (int)array_length(items)) return NULL;
    *count = n;
    return items;
}

static int filter_active(void *component) {
    void *enabled = component ? filter_invoke(search_ui.active, component, NULL) : NULL;
    return enabled && FIELD(enabled, 16, uint8_t);
}

#ifndef __ANDROID__
static void *filter_screen(void *klass) {
    if (!klass) return NULL;
    void *result = filter_invoke(search_ui.find, NULL, (void *[]){type_of(klass)});
    return filter_active(result) ? result : NULL;
}
#endif

// The game can open a page over a filtered list and leave the old one
// enabled underneath. Pages are siblings, and the last active one is on top.
// Return the front window only if it differs from the cached page.
static void *filter_front_window(void *page) {
    void *own = page ? filter_invoke(m_component_tr, page, NULL) : NULL;
    void *pages;
    if (own) pages = filter_invoke(m_parent, own, NULL);
    else {
        void *root = filter_invoke(search_ui.find_go, NULL, (void *[]){il2cpp.string_new("/containers/window_system")});
        pages = root ? filter_invoke(m_go_tr, root, NULL) : NULL;
    }
    void *count = pages ? filter_invoke(m_child_count, pages, NULL) : NULL;
    for (int i = count ? FIELD(count,16,int)-1 : -1; i >= 0; i--) {
        void *other = filter_invoke(m_child, pages, (void *[]){&i});
        if (!other || other == own) return NULL;
        void *go = filter_invoke(m_component_go, other, NULL);
        if (go && unboxed_bool(filter_invoke(m_active_self, go, NULL))) return go;
    }
    return NULL;
}

static int filter_fading_in(void *fader) {
    static Method *get_alpha;
    if (!get_alpha) get_alpha = find_method(find_class("UnityEngine","CanvasGroup"), "get_alpha", 0, NULL);
    void *alpha = fader && get_alpha ? filter_invoke(get_alpha, fader, NULL) : NULL;
    return alpha && FIELD(alpha,16,float) > 0;
}

// How far right a component stands, in the world all of a screen's parts share.
static int filter_across(void *component, float *x) {
    static Method *get_position;
    if (!get_position) get_position = find_method(find_class("UnityEngine","Transform"), "get_position", 0, NULL);
    void *tr = component ? filter_invoke(m_component_tr, component, NULL) : NULL;
    void *at = tr && get_position ? filter_invoke(get_position, tr, NULL) : NULL;
    if (!at) return 0;
    *x = FIELD(at,16,float);
    return 1;
}

// A summon with a promotion movie shows the game's Skills button between
// Collection and Rates, where the Filter button is. The Filter then stands
// under one of the two: the one Mama's words do not hang from, which depends
// on the shape of the screen. 0: no Skills. 1: under Collection. 2: Collection
// is hidden, in its place. 3: under Rates.
static int filter_skills(void *view) {
    if (!filter_fading_in(filter_ref(view, "_promotionMovieCanvasGroup"))) return 0;
    if (!filter_fading_in(filter_ref(view, "_collectionBonusButtonCanvasGroup"))) return 2;
    float words, collection, rates;
    if (!filter_across(filter_ref(view, "_momText"), &words) ||
        !filter_across(filter_ref(view, "_collectionBonusButton"), &collection) ||
        !filter_across(filter_ref(view, "_rateInfoButton"), &rates)) return 1;
    float left = words-collection, right = words-rates;
    return left*left < right*right ? 3 : 1;
}

#ifdef __ANDROID__
// Messages and movies the game plays over a page. Unity draws them above its
// own Filter button, but Android's button is a view above the game. Each is an
// active child of the headupdisplay object while it plays.
static int filter_passing(void *header, void *klass) {
    void *hud = klass ? filter_invoke(m_component_tr, header, NULL) : NULL;
    for (int i = 0; hud && i < 8 && !named(filter_invoke(m_component_go, hud, NULL), "headupdisplay"); i++)
        hud = filter_invoke(m_parent, hud, NULL);
    void *count = hud ? filter_invoke(m_child_count, hud, NULL) : NULL;
    for (int i = count ? FIELD(count,16,int)-1 : -1; i >= 0; i--) {
        void *child = filter_invoke(m_child, hud, (void *[]){&i});
        void *go = child ? filter_invoke(m_component_go, child, NULL) : NULL;
        if (go && unboxed_bool(filter_invoke(m_active_self, go, NULL)) &&
            filter_invoke(m_get_component, go, (void *[]){type_of(klass)})) return 1;
    }
    return 0;
}

// Mission and limited-sale messages slide over the page title.
// Summons alone puts the button on the right.
static int filter_notified(void *header) {
    static void *klass;
    if (!klass) klass = find_class("Dark.View.HeadUpDisplay.Mission", "MissionAchievementNotificationAction");
    return filter_passing(header, klass);
}

// The Skills button of a summon plays its movie over the whole screen.
static int filter_film(void *header) {
    static void *klass;
    if (!klass) klass = find_class("Dark.View.HeadUpDisplay.MomPromotion", "MomPromotionAction");
    return filter_passing(header, klass);
}

static void filter_setup(JNIEnv *env, jclass cls) {
    search_ui.ready = -1;
    search_ui.poll = (*env)->GetStaticMethodID(env, cls, "poll", "(IIZI)I");
    if (!search_ui.poll) { (*env)->ExceptionClear(env); return; }
    search_ui.results = (*env)->GetStaticMethodID(env, cls, "results", "(III[Ljava/lang/String;[I[I)V");
    if (!search_ui.results) { (*env)->ExceptionClear(env); return; }
    search_ui.selection = (*env)->GetStaticMethodID(env, cls, "selection", "(I)[I");
    if (!search_ui.selection) { (*env)->ExceptionClear(env); return; }
    search_ui.favorite = (*env)->GetStaticMethodID(env, cls, "favorite", "(IIIZ)I");
    if (!search_ui.favorite) (*env)->ExceptionClear(env);
#else
static void filter_setup(void) {
    search_ui.ready = -1;
#endif
    search_ui.dialogs = find_method(find_class("Dark.View.UserInterface.Dialog", "DialogManager"), "get_Instance", 0, NULL);
    search_ui.dialog_open = find_method(find_class("Dark.View.UserInterface.Dialog", "DialogManagerBase"), "get_IsOpenDialog", 0, NULL);
    search_ui.find = find_method(k_object, "FindObjectOfType", 1, "System.Type");
    search_ui.active = find_method(k_behaviour, "get_isActiveAndEnabled", 0, NULL);
    search_ui.summons = find_class("Dark.View.UserInterface", "GachaTopScreenPresenter");
    search_ui.quests = find_class("Dark.View.UserInterface.Outgame.Quest", "EventQuestTopScreenPresenter");
    search_ui.find_go = find_method(k_gameobject, "Find", 1, NULL);
    search_ui.shop = find_class("Dark.View.UserInterface.OutGame", "ShopPremiumScreenPresenter");
    search_ui.exchange = find_class("Dark.View.UserInterface.OutGame", "ShopExchangeScreenPresenter");
    void *rect = find_class("Dark.View.UserInterface.ScrollView", "DarkScrollRect");
    void *tab = find_class("Dark.View.UserInterface.Outgame", "VerticalTab");
    search_ui.snap = find_method(rect, "ForceSnapFocus", 2, NULL);
    search_ui.normalized_position = find_method(rect, "get_normalizedPosition", 0, NULL);
    search_ui.recycle_scroll = find_method(find_class("Dark.View.UserInterface.Parts", "RecycleList"), "OnScroll", 1, NULL);
    search_ui.select = find_method(search_ui.summons, "ChangeSelectedGacha", 1, NULL);
    search_ui.scroll = find_method(tab, "ForceScroll", 1, NULL);
    void *dark_tab = find_class("Dark.View.UserInterface.Parts", "DarkTab");
    search_ui.change = find_method(dark_tab, "ChangeActiveIndex", 1, NULL);
    search_ui.refresh = find_method(search_ui.summons, "UpdateGachaListView", 0, NULL);
    search_ui.rebuild = find_method(find_class("UnityEngine.UI","LayoutRebuilder"), "ForceRebuildLayoutImmediate",1,NULL);
    if (!search_ui.snap || !search_ui.select || !search_ui.refresh || !search_ui.hold ||
        !search_ui.target || !search_ui.release || !search_ui.assign || !search_ui.element_class) search_ui.summons = NULL;
    if (!search_ui.scroll || !search_ui.change) search_ui.quests = search_ui.shop = search_ui.exchange = NULL;
    if (search_ui.find && search_ui.find_go && search_ui.active) search_ui.ready = 1;
}

// Classify the currently shown offer from DataGacha, including the switch
// from a free draw to a ticket or gem draw. A title alone cannot tell us.
static int filter_offer(void *data) {
    int flags = filter_number(data, "<GachaModeType>k__BackingField") == 2 ? 4 : 0;
    if (filter_number(data, "<GachaLabelType>k__BackingField") != 1) return flags;
    int count = 0;
    void *phases = filter_array(filter_ref(data, "<GachaPricePhase>k__BackingField"), &count);
    for (int i = 0; i < count; i++) {
        void *phase = array_item(phases, i);
        uint8_t *enabled = filter_field(phase, "<IsEnabled>k__BackingField");
        int32_t *price = filter_field(phase, "<Price>k__BackingField");
        if (!enabled || !*enabled || !price) continue;
        void *currency = filter_ref(phase, "<DataPriceType>k__BackingField");
        if (*price == 0) flags |= 1;
        else switch (filter_number(currency, "<PriceType>k__BackingField")) {
            case 1: flags |= 256; break;
            case 2: flags |= 128; break;
            case 3: flags |= 2; break;
        }
    }
    return flags;
}

// Use the DataShop enums even when several tabs have the same translated name.
// Bits 0..7 select a type and 8..11 select a refresh period.
static int filter_shop_tags(int kind, int type, int refresh) {
    int tags;
    if (kind == FILTER_EXCHANGE) {
        tags = type >= 1 && type <= 8 ? 1 << (type-1) : 1;
    } else {
        switch (type) {
            case 1: tags=1; break;       // gems
            case 7: case 8: tags=2; break; // packs
            case 9: tags=4; break;       // missions
            case 10: tags=8; break;      // Mama's Choice
            case 11: tags=16; break;     // monthly pass
            default: tags=32; break;
        }
    }
    if (refresh >= 1 && refresh <= 4) tags |= 256 << (refresh-1);
    return tags;
}

static int filter_summon_id(void *row) {
    int id = filter_number(row, "<GachaId>k__BackingField");
    return id > 1000000000 ? (id - 1000000000) / 10 : id;
}

static void *filter_row_data(int kind, void *row, int *id, int *type) {
    if (kind == FILTER_SUMMONS) {
        *id = filter_summon_id(row);
        *type = filter_offer(row);
        void *name = filter_ref(row, "<BannerAssetName>k__BackingField");
        return name ? name : filter_ref(row, "<GachaAssetName>k__BackingField");
    }
    if (kind == FILTER_QUESTS) {
        *id = filter_number(row, "<EventQuestChapterId>k__BackingField");
        *type = filter_number(row, "<EventQuestType>k__BackingField");
        return filter_ref(row, "<EventQuestName>k__BackingField");
    }
    *id = filter_number(row, "<ShopId>k__BackingField");
    *type = filter_shop_tags(kind, filter_number(row, kind == FILTER_EXCHANGE ?
        "<ShopExchangeType>k__BackingField" : "<ShopType>k__BackingField"),
        filter_number(row, "<ShopUpdatableLabelType>k__BackingField"));
    return filter_ref(row, "<Name>k__BackingField");
}

#ifdef __ANDROID__
static void filter_rows(JNIEnv *env, jclass cls, int kind, void *rows, int count, int restore, int live) {
    if ((*env)->PushLocalFrame(env, 12) < 0) { (*env)->ExceptionClear(env); return; }
    jclass string = (*env)->FindClass(env, "java/lang/String");
    jobjectArray labels = string ? (*env)->NewObjectArray(env, count, string, NULL) : NULL;
    jintArray ids = labels ? (*env)->NewIntArray(env, count) : NULL;
    jint numbers[2048] = {0};
    jintArray categories = ids ? (*env)->NewIntArray(env, count) : NULL;
    jint types[2048] = {0};
    // The presenter supplies only the active tab. A few premium assets also
    // start with "chapter_", so use its label instead of the filename.
    int label = kind == FILTER_SUMMONS && count ? filter_number(array_item(rows,0), "<GachaLabelType>k__BackingField") : 0;
    // The low byte is the game's label. Higher bits describe the snapshot.
    if (restore) label|=256;
    if (live) label|=512;
    if (categories) {
        for (int i = 0; i < count; i++) {
            void *name = filter_row_data(kind, array_item(rows,i), &numbers[i], &types[i]);
            if (kind == FILTER_EXCHANGE && filter_hidden_exchange[i]) types[i] |= 4096; // EXCHANGE_HIDDEN
            if (!name || strcmp(search_ui.class_name(search_ui.object_class(name)), "String")) continue;
            int length = il2cpp.string_length(name);
            if (length < 1 || length > 512) continue;
            jstring value = (*env)->NewString(env, il2cpp.string_chars(name), length);
            if (!value) break;
            (*env)->SetObjectArrayElement(env, labels, i, value);
            (*env)->DeleteLocalRef(env, value);
            if ((*env)->ExceptionCheck(env)) break;
        }
        if (!(*env)->ExceptionCheck(env)) (*env)->SetIntArrayRegion(env, categories, 0, count, types);
        if (!(*env)->ExceptionCheck(env)) (*env)->SetIntArrayRegion(env, ids, 0, count, numbers);
        if (!(*env)->ExceptionCheck(env))
            (*env)->CallStaticVoidMethod(env, cls, search_ui.results, kind, search_ui.generation, label, labels, ids, categories);
    }
    if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
    (*env)->PopLocalFrame(env, NULL);
}

#endif

// Unity owns both lists. Keep the full set of offers alive while the
// presenter points at a filtered copy. Never edit the catalog or prices.
#define GACHA_LIST "_selectedGachaTypeGachas"

static uintptr_t filter_identity(void *page, void *rows, int count) {
    uintptr_t id = (uintptr_t)page ^ (uintptr_t)rows ^ (uintptr_t)count;
    for (int i = 0; i < count; i++) id = id * 31u + (uintptr_t)array_item(rows, i);
    return id;
}

static void filter_release(void) {
    if (search_ui.full) search_ui.release(search_ui.full);
    search_ui.full = 0;
    search_ui.applied = 0;
    search_ui.finish_quest = 0;
}

static int filter_run(Method *method, void *object, void **args) {
    if (!method || !method->pointer) return 0;
    void *exc = NULL;
    il2cpp.runtime_invoke(method, object, args, &exc);
    return !exc;
}

// DataGacha[] is owned by the presenter. Never modify its backing store.
static void *filter_subset(void *items, int *indices, int len) {
    void *element = search_ui.element_class(search_ui.object_class(items));
    if (!element) return NULL;
    void *array = il2cpp.array_new(element, len);
    if (!array) return NULL;
    for (int i = 0; i < len; i++)
        search_ui.assign(array, &FIELD(array, 32+i*sizeof(void *), void *), array_item(items, indices[i]));
    return array;
}

static int filter_summons(void *page, void *list, void *source, void *items, int *indices, int len, int reset) {
    void **shown = filter_field(page, GACHA_LIST);
    int *selected = filter_field(page, "_selectedGachaIndex");
    if (source != items || !shown || !selected || !search_ui.refresh) return 0;
    void *subset = reset ? source : filter_subset(items, indices, len);
    if (!subset) return 0;
    if (!search_ui.full) search_ui.full = search_ui.hold(source, 0);
    if (!search_ui.full) return 0;
    void *old = *shown;
    // Keep the same scroll position when a heart moves a summon. Removing
    // the last row in Favorites only falls back to the preceding row.
    // Expanded lists must rebuild at zero to keep recycled tiles in sync.
    int previous = *selected, focus = 0;
    if (search_ui.reorder && previous > 0 && len > 0 && (size_t)len <= array_length(old)) {
        focus = previous < len ? previous : len - 1;
    }
    *selected = focus;
    search_ui.assign(page, shown, subset);
    int ok = filter_run(search_ui.refresh, page, NULL);
    if (!ok || *shown != subset || filter_number(list,"_snapListCount") != len) {
        *selected = previous;
        search_ui.assign(page,shown,old);
        filter_run(search_ui.refresh, page, NULL);
        return 0;
    }
    uint8_t skip = 1;
    filter_invoke(search_ui.snap, list, (void *[]){&focus, &skip});
    // An unchanged offset emits no scroll event. Refill the recycled tiles
    // above the selected row as well as those below it.
    if (focus > 0) {
        void *tiles = filter_ref(page, "_gachaButtonRecycleList");
        void *pos = filter_invoke(search_ui.normalized_position, list, NULL);
        if (tiles && pos) filter_invoke(search_ui.recycle_scroll, tiles, (void *[]){&FIELD(pos,16,float)});
    }
    filter_invoke(search_ui.select, page, (void *[]){&focus});
    return 1;
}

#include "summon_select.h"
#include "summon_stock.h"
#include "filter_request.h"
#include "subquest_rows.h"
#include "quest_pace.h"
#include "ui_lists.h"

// Both the summon heart and the filter controls send taps to the copied button.
static int filter_bind(void *go, void *button) {
    void *action = button ? il2cpp.object_new(k_action) : NULL;
    void *callback = SELECT_TAP_ADDRESS;
    if (!action || !callback) return 0;
    FIELD(action,f_method_ptr,void *) = callback;
    search_ui.assign(action,&FIELD(action,f_target,void *),go);
    FIELD(action,f_method,void *) = m_on_tap_help;
    filter_invoke(m_register_tap,button,(void *[]){action});
    return 1;
}

// VerticalTab registers each click against the original chapter or shop index.
// Change only visibility and sibling order, preserving the original callbacks.
static int filter_vertical(void *page, void *list, int *indices, int len, int count, int reset) {
    void *content = filter_ref(list,"_content");
    if (!content) return 0;
    const char *class_name = search_ui.class_name(search_ui.object_class(content));
    if (!strcmp(class_name,"GameObject")) content = filter_invoke(m_go_tr,content,NULL);
    else if (strcmp(class_name,"RectTransform") && strcmp(class_name,"Transform")) return 0;
    if (!content) return 0;
    void *child_count = filter_invoke(m_child_count,content,NULL);
    int n = child_count ? FIELD(child_count,16,int) : -1;
    if (n != count) return 0;
    // The shop can replace its DataShop objects after a purchase while
    // retaining the already filtered hierarchy. DarkTab's callback array
    // still identifies each original row, regardless of its sibling index.
    int total;
    void *buttons=filter_array(filter_ref(list,"_tabButtons"), &total);
    if (!buttons || total!=n) return 0;
    void *children[FILTER_MAX], *objects[FILTER_MAX];
    uint8_t visible[FILTER_MAX] = {0};
    for (int i=0; i<n; i++) {
        void *button = array_item(buttons,i);
        children[i] = button ? filter_invoke(m_component_tr,button,NULL) : NULL;
        if (!children[i] || filter_invoke(m_parent,children[i],NULL)!=content) return 0;
        objects[i] = filter_invoke(m_component_go,button,NULL);
        if (!objects[i]) return 0;
    }
    int sorted = 0, current = quest_selected(list, page);
    for (int i=0; i<len; i++) {
        visible[indices[i]]=1;
        if (i && indices[i] < indices[i-1]) sorted = 1;
    }
    // An explicit sort starts at the first result. Refreshing inventory
    // keeps the selected shop whenever it still matches.
    int keep = (!sorted || search_ui.shop_refresh) && current >= 0 && current < n && visible[current];
    int target = keep ? current : indices[0];
#ifdef BUNKER_MOBILE_QUEST_ROWS
    quest_row_restore(target, 1);
#endif
    if (current != target) {
        filter_invoke(m_set_active,objects[target],(void *[]){&visible[target]});
        filter_invoke(search_ui.change,list,(void *[]){&target});
        // Hiding a selected row in the same frame interrupts its highlight
        // animation. Finish the layout after DarkTab has switched, using
        // the same generation and original indices. Never keep Unity pointers.
        if (!reset && !search_ui.finish_quest && current >= 0 && current < n && !visible[current]) {
            search_ui.finish_quest = search_ui.next + 520;
            return 2;
        }
    }
    for (int i=0; i<n; i++) {
        if (visible[i] != unboxed_bool(filter_invoke(m_active_self,objects[i],NULL)))
            filter_invoke(m_set_active,objects[i],(void *[]){&visible[i]});
    }
    // Move the requested rows to the front. Hidden siblings retain their relative order.
    for (int i=0; i<len; i++) {
        if (children[indices[i]] != filter_invoke(m_child,content,(void *[]){&i}))
            filter_invoke(m_sibling, children[indices[i]], (void *[]){&i});
    }
    memcpy(search_ui.order,indices,len*sizeof(int));
    search_ui.quest_matches = len;
    search_ui.quest_index = -1;
    search_ui.repair_rows = 1;
#ifdef BUNKER_MOBILE_QUEST_ROWS
    quest_rows.dirty = 1;
#endif
    filter_invoke(search_ui.rebuild,NULL,(void *[]){content});
    quest_enter_rows(objects,indices,len);
    // ForceScroll looks up the original button, even after moving siblings.
    filter_invoke(search_ui.scroll,list,(void *[]){&target});
    return 1;
}

#ifndef __ANDROID__
#include "filter_unity.h"
#endif
#include "summon_favorite.h"

static void filter_apply(
#ifdef __ANDROID__
    JNIEnv *env, jclass cls,
#endif
    int kind, void *page, void *list, void *source, void *items, int count) {
#ifdef __ANDROID__
    jintArray selected = (*env)->CallStaticObjectMethod(env,cls,search_ui.selection,search_ui.generation);
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); return; }
    if (!selected) return;
    int len = (*env)->GetArrayLength(env,selected);
    jint indices[FILTER_MAX];
    if (len > 0 && len <= count) (*env)->GetIntArrayRegion(env,selected,0,len,indices);
    (*env)->DeleteLocalRef(env,selected);
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); return; }
#else
    int indices[FILTER_MAX];
    int len = unity_filter_selection(indices, count);
#endif
    if (len < 0 || len > count) return;
    int reset = !len;
    if (reset) {
        if (!search_ui.applied && !search_ui.shop_refresh) {
            filter_remember_sources(kind,items,0,NULL);
            return;
        }
        len = count;
        for (int i=0; i<count; i++) indices[i] = i;
    }
    uint8_t used[FILTER_MAX] = {0};
    for (int i=0; i<len; i++) {
        if (indices[i]<0 || indices[i]>=count || used[indices[i]]) return;
        used[indices[i]] = 1;
    }
    int ok = kind == FILTER_SUMMONS ? filter_summons(page,list,source,items,indices,len,reset) :
                                     filter_vertical(page,list,indices,len,count,reset);
    if (ok == 2) return; // pending tab animation
    if (!ok) {
        say("Filter: could not refresh this screen");
        return;
    }
    filter_remember_sources(kind,items,len<count ? count : 0,used);
    if (reset) filter_release();
    else search_ui.applied = 1;
    search_ui.shop_refresh = 0;
    if (kind == FILTER_SUMMONS) {
        favorite_reset();
        int n = 0;
        void *active = filter_array(filter_ref(page,GACHA_LIST), &n);
        search_ui.identity = filter_identity(page,active,n);
    }
}

// Switching to another filterable page replaces the one saved order. Restore
// the covered list first so returning to it never leaves rows hidden or moved.
static void filter_restore_page(void *page) {
    int kind = search_ui.last_kind, count;
    const char *field = kind == FILTER_SUMMONS ? GACHA_LIST :
                        kind == FILTER_QUESTS ? "_eventQuestChapterDataList" : "_dataShops";
    void *items = filter_array(filter_ref(page,field), &count);
    if (!items || filter_identity(page,items,count) != search_ui.identity) return;
    if (kind == FILTER_SUMMONS) {
        void *full = search_ui.target(search_ui.full);
        if (filter_array(full,&count))
            filter_summons(page,filter_ref(page,"_gachaButtonScrollRect"),full,full,NULL,count,1);
    } else {
        void *list = filter_ref(page, kind == FILTER_QUESTS ? "_eventQuestVerticalTab" : "_shopVerticalTab");
        int order[FILTER_MAX];
        for (int i=0; i<count; ++i) order[i] = i;
        filter_vertical(page,list,order,count,count,1);
    }
}

static void filter_tick(void *header) {
#ifdef __ANDROID__
#define FILTER_ENV env, cls,
#else
#define FILTER_ENV
#endif
    if (search_ui.ready < 0 || !search_ui.object_class || !search_ui.class_name) return;
    struct timespec now;
#if defined(_WIN32)
    timespec_get(&now, TIME_UTC);
#else
    clock_gettime(CLOCK_MONOTONIC, &now);
#endif
    int64_t ms = now.tv_sec * 1000LL + now.tv_nsec / 1000000;
#ifdef BUNKER_MOBILE_QUEST_ROWS
    quest_rows_tick(ms);
#endif
    if (ms < search_ui.next) return;
    // While a filter is visible, reply within a few frames of a button tap.
    search_ui.next = ms + (search_ui.last_kind ? 80 : 250);
#ifdef __ANDROID__
    jclass cls = NULL;
    JNIEnv *env = bunker_filter_env(&cls);
    if (!env || !cls) return;
    if (!search_ui.ready) filter_setup(env, cls);
#else
    if (!search_ui.ready) filter_setup();
#endif
    if (search_ui.ready < 0) return;

    // Inspect only the front window. Other menus and dialogs can temporarily
    // cover a list without taking over the filter.
    void *cached = search_ui.page ? search_ui.target(search_ui.page) : NULL;
    if (!cached || !FIELD(cached,16,void *) || !filter_active(cached)) cached = NULL;
    void *page = cached;
    void *front = filter_front_window(cached);
    if (front) {
        void *classes[] = {search_ui.summons, search_ui.quests, search_ui.shop, search_ui.exchange};
        for (int i=0; i<4; ++i) {
            if (!classes[i]) continue;
            void *candidate = filter_invoke(m_get_component,front,(void *[]){type_of(classes[i])});
            if (filter_active(candidate)) { page = candidate; break; }
        }
    }
    void *list = NULL, *source = NULL, *items = NULL;
    int count = 0, kind = 0;
    void *klass = page ? search_ui.object_class(page) : NULL;
    if (page && klass == search_ui.summons) {
        list = filter_ref(page, "_gachaButtonScrollRect");
        if (filter_active(list)) {
            source = filter_ref(page,GACHA_LIST);
            items = filter_array(source,&count);
            if (items && source == items) kind = FILTER_SUMMONS;
        }
    } else if (page && (klass != search_ui.quests || filter_number(page, "_menuCategoryType") != 2)) {
        // CharacterExQuest (2) shares the presenter with Subquests. Its
        // character grid has no filterable chapter list, even with a live tab.
        int quest = klass == search_ui.quests;
        list = filter_ref(page, quest ? "_eventQuestVerticalTab" : "_shopVerticalTab");
        uint8_t *ready = filter_field(list,"_isEndSetup");
        if (ready && *ready && filter_active(list)) {
            source = filter_ref(page, quest ? "_eventQuestChapterDataList" : "_dataShops");
            items = filter_array(source,&count);
            if (items) kind = quest ? FILTER_QUESTS : klass == search_ui.shop ? FILTER_SHOP : FILTER_EXCHANGE;
        }
    }
    if (kind == FILTER_SUMMONS) select_tick(page);
    summon_stock_tick(kind == FILTER_SUMMONS ? page : NULL);
    if (!kind && !search_ui.last_kind) return;
    uintptr_t identity = filter_identity(page,items,count);
    if (identity != search_ui.identity || kind != search_ui.last_kind) {
        if (search_ui.last_kind == FILTER_SUMMONS) favorite_reset();
        int filtered = search_ui.applied || search_ui.shop_refresh;
        if (cached && cached != page && filtered) filter_restore_page(cached);
        search_ui.shop_refresh = filtered && kind >= FILTER_SHOP && cached == page;
        filter_release();
        if (search_ui.page) search_ui.release(search_ui.page);
        search_ui.page = kind && search_ui.hold && search_ui.target && search_ui.release
            ? search_ui.hold(page, 0) : 0;
        search_ui.identity = identity;
        search_ui.generation++;
        search_ui.reorder=0;
        search_ui.last_kind = kind;
        filter_io_reset(kind,ms);
        if (search_ui.shop_refresh) filter_io.restore = ms;
        search_ui.quest_index = -1;
        search_ui.quest_matches = 0;
        search_ui.check_title = 0;
#ifdef BUNKER_MOBILE_QUEST_ROWS
        quest_rows_bind(kind == FILTER_QUESTS ? list : NULL, count, ms);
        if (quest_rows.list) quest_pace_bind();
#endif
    }
#ifndef BUNKER_MOBILE_QUEST_ROWS
    if (kind == FILTER_QUESTS) quest_rows_watch(list, count, ms);
#endif
    // A dialog or another page covers the filter.
    int shown = kind;
    if (front && page == cached) shown = 0;
    else if (kind) {
        void *dialogs = filter_invoke(search_ui.dialogs, NULL, NULL);
        if (dialogs && unboxed_bool(filter_invoke(search_ui.dialog_open, dialogs, NULL))) shown = 0;
    }
#ifdef __ANDROID__
    int skills = shown == FILTER_SUMMONS ? filter_skills(filter_ref(page, "_view")) : 0;
    int covered = shown == FILTER_QUESTS || shown == FILTER_SHOP ? filter_notified(header) : skills && filter_film(header);
    int request = (*env)->CallStaticIntMethod(env, cls, search_ui.poll, shown, search_ui.generation,
                                                (jboolean)covered, skills);
    if ((*env)->ExceptionCheck(env)) { (*env)->ExceptionClear(env); return; }
#else
    int request = unity_filter_poll(header, shown);
    // Reuse the applied filters and the original rows after the tap returns.
    if (shown==FILTER_SUMMONS && !request && search_ui.reorder) request=-2;
#endif
    if (request==-1) search_ui.reorder=0;
    if (kind == FILTER_SUMMONS) favorite_tick(page, shown && !request);
    if (shown >= FILTER_QUESTS && search_ui.quest_matches && !search_ui.finish_quest)
        quest_check_title(list, quest_selected(list, page), ms);
    if (kind >= FILTER_QUESTS && search_ui.finish_quest) {
        if (request) search_ui.finish_quest = 0;
        else if (shown && ms >= search_ui.finish_quest) {
            filter_apply(FILTER_ENV kind,page,list,source,items,count);
            search_ui.finish_quest = 0;
            return;
        }
    }
    if (!shown) return;
    if (!request && filter_io.restore && ms>=filter_io.restore) request=-3;
    if (!request && !filter_io.request) return;
    if (kind == FILTER_SUMMONS && search_ui.full) {
        source = search_ui.target(search_ui.full);
        items = filter_array(source,&count);
        if (!items) return;
    }
    if (request == -1 || request == -3) filter_query(kind,items,count,request,ms);
    if (filter_io.request) {
        request=filter_reply(ms,kind,count);
        if (!request) return;
        // The unfiltered DataGacha list is also the source of the banner names.
#ifdef __ANDROID__
        filter_rows(env, cls, kind, items, count, request==-3, filter_io.token!=0);
#else
        if (unity_filter_rows(kind, items, count, request==-3))
            filter_apply(kind,page,list,source,items,count);
        else if (request==-3 && search_ui.shop_refresh) {
            // The last purchase may have exhausted every affordable offer.
            filter_restore_page(page);
            search_ui.shop_refresh = 0;
        }
#endif
    } else if (request == -2) {
        filter_apply(FILTER_ENV kind,page,list,source,items,count);
        search_ui.reorder=0;
    }
}
#undef FILTER_ENV
