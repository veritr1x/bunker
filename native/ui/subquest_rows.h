// VerticalTab keeps callbacks and animation state in the original button order.
// Moving a button while it is fading can leave its two title groups transparent
// even though the badges and chapter presenter are already showing.
static int quest_selected(void *list, void *page) {
    int *index = filter_field(list, "_activateIndex");
    return index ? *index : filter_number(page, "_currentTabIndex");
}

// PlayIn walks siblings over several frames. A row moved ahead of that
// walk stays transparent and ignores selection changes until it enters.
static void quest_enter_rows(void **objects, const int *indices, int len) {
    void *tab = find_class("Dark.View.UserInterface.Outgame","VerticalTabButton");
    Method *enter = tab ? find_method(tab,"PlayInAnimationAsync",1,NULL) : NULL;
    if (!enter) return;
    void *type = type_of(tab);
    for (int i=0; i<len; ++i) {
        void *row = filter_invoke(m_get_component,objects[indices[i]],(void *[]){type});
        uint8_t *entered = row ? filter_field(row,"_isIn") : NULL;
        if (entered && !*entered) {
            void *token = NULL;  // default CancellationToken
            filter_invoke(enter,row,(void *[]){&token});
        }
    }
}

static void quest_check_title(void *list, int index, int64_t now) {
    if (index != search_ui.quest_index) {
        search_ui.quest_index = index;
        search_ui.check_title = now + 550;
    }
    if (!search_ui.check_title || now < search_ui.check_title) return;
    search_ui.check_title = 0;
    int n;
    void *buttons = filter_array(filter_ref(list, "_tabButtons"), &n);
    if (!buttons || index < 0 || index >= n) return;
    // Hiding a row can interrupt its entrance or either title fade. Once
    // the layout settles, check every result once, including after Reset.
    // Ordinary selection changes only need the selected row.
    void *group = find_class("UnityEngine","CanvasGroup");
    if (!group) return;
    Method *alpha = find_method(group, "get_alpha", 0, NULL);
    Method *set = find_method(group, "set_alpha", 1, NULL);
    float full = 1;
    int count = search_ui.repair_rows ? search_ui.quest_matches : 1;
    for (int i=0; i<count; ++i) {
        int slot = search_ui.repair_rows ? search_ui.order[i] : index;
        if (slot < 0 || slot >= n) continue;
        void *button = array_item(buttons,slot);
        void *on = filter_ref(button, "_activeCanvasGroup");
        void *off = filter_ref(button, "_inactiveCanvasGroup");
        if (!on || !off) continue;
        void *a = filter_invoke(alpha, on, NULL), *b = filter_invoke(alpha, off, NULL);
        if (!a || !b || FIELD(slot==index ? a : b,16,float) > .01f) continue;
        // A tap during the entrance can leave the opposite title visible.
        // Ask the row to finish the transition using its own animator.
        void *tab = find_class("Dark.View.UserInterface.Outgame","VerticalTabButton");
        void *go = filter_invoke(m_component_go,button,NULL);
        void *row = go && tab ? filter_invoke(m_get_component,go,(void *[]){type_of(tab)}) : NULL;
        if (row && filter_run(find_method(tab,slot==index ? "OnActive" : "OnInactive",0,NULL),row,NULL)) continue;
        if (FIELD(a,16,float) <= .01f && FIELD(b,16,float) <= .01f)
            filter_invoke(set,slot==index ? on : off,(void *[]){&full});
    }
    search_ui.repair_rows = 0;
}

// Unity resets a badge's Animator when its row is hidden, and the game leaves it
// disabled on the first frame of its loop. Play it again when the row returns.
static void quest_badges_replay(void *go) {
    static void *badge;
    static Method *replay;
    static size_t shown;
    static int looked;
    if (!looked) {
        looked = 1;
        badge = find_class("Dark.View.UserInterface.Outgame", "BadgeBase");
        if (badge && !find_offset(badge, "_isIn", &shown)) replay = find_method(badge, "ReplayAnimation", 0, NULL);
    }
    if (!replay) return;
    uint8_t yes = 1, no = 0;
    void *all = filter_invoke(m_components, go, (void *[]){type_of(badge), &yes, &yes, &no, &no, NULL});
    for (size_t i = 0; i < array_length(all); ++i) {
        void *one = array_item(all, i);
        if (one && FIELD(one, shown, uint8_t)) filter_invoke(replay, one, NULL);
    }
}

#if defined(__ANDROID__) || defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
// Desktop has its own DarkScrollRect culling. Leave each layout slot and
// click handler intact. Only suspend the visual child outside the viewport;
// it includes the animated label, mask, and campaign countdowns.
#define BUNKER_MOBILE_QUEST_ROWS
static struct {
    void *(*resolve)(const char *);
    int (*count)(void *);
    void *(*child)(void *, int);
    void (*rect)(void *, float *);
    void (*position)(void *, float *);
    void (*local)(void *, const float *, float *);
    uint32_t list, hidden[FILTER_MAX];
    int count_rows, dirty, selected;
    int64_t warm, last_tick;
    float y, height;
} quest_rows;

static void quest_rows_setup(void) {
    if (!quest_rows.resolve || !search_ui.hold || !search_ui.target || !search_ui.release) return;
    quest_rows.count = quest_rows.resolve("UnityEngine.Transform::get_childCount");
    if (!quest_rows.count) quest_rows.count = quest_rows.resolve("UnityEngine.Transform::GetChildCount");
    quest_rows.child = quest_rows.resolve("UnityEngine.Transform::GetChild");
    quest_rows.rect = quest_rows.resolve("UnityEngine.RectTransform::get_rect_Injected");
    quest_rows.position = quest_rows.resolve("UnityEngine.Transform::get_position_Injected");
    quest_rows.local = quest_rows.resolve("UnityEngine.Transform::InverseTransformPoint_Injected");
}

static void quest_row_restore(int index, int play) {
    uint32_t handle = quest_rows.hidden[index];
    if (!handle) return;
    void *go = search_ui.target(handle);
    uint8_t yes = 1;
    if (go && FIELD(go,16,void *)) {
        filter_invoke(m_set_active, go, (void *[]){&yes});
        if (play) quest_badges_replay(go);
    }
    search_ui.release(handle);
    quest_rows.hidden[index] = 0;
}

static void quest_rows_bind(void *list, int count, int64_t now) {
    if (quest_rows.list) {
        for (int i = 0; i < quest_rows.count_rows; ++i) quest_row_restore(i, list != NULL);
        search_ui.release(quest_rows.list);
        quest_rows.list = 0;
    }
    if (list && !quest_rows.child) quest_rows_setup();
    if (!list || count < 16 || !quest_rows.child || !quest_rows.count ||
        !quest_rows.rect || !quest_rows.position || !quest_rows.local) return;
    quest_rows.list = search_ui.hold(list, 0);
    quest_rows.count_rows = count;
    quest_rows.dirty = 1;
    // Hidden badge entry animations stop before their text binds. Give them
    // two seconds of animation time, including on the slowest devices.
    quest_rows.last_tick = now;
    quest_rows.warm = 2000;
}

static void quest_rows_tick(int64_t now) {
    if (!quest_rows.list || search_ui.finish_quest) return;
    if (quest_rows.warm > 0) {
        int64_t elapsed = now - quest_rows.last_tick;
        quest_rows.last_tick = now;
        quest_rows.warm -= elapsed > 100 ? 100 : elapsed;
        return;
    }
    void *list = search_ui.target(quest_rows.list);
    if (!list || !FIELD(list,16,void *)) return;
    void *scroll = filter_ref(list, "_darkScrollRect");
    void *view = filter_ref(scroll, "_viewPort"), *content = filter_ref(scroll, "_content");
    int n = quest_rows.count_rows;
    if (!content || !view || search_ui.object_class(content) != k_rect || search_ui.object_class(view) != k_rect ||
        !FIELD(content,16,void *) || !FIELD(view,16,void *) || quest_rows.count(content) != n) return;
    float bounds[4], world[3], local[3];
    quest_rows.rect(view, bounds);
    if (bounds[3] <= 0) return;
    quest_rows.position(content, world);
    quest_rows.local(view, world, local);
    int selected = quest_selected(list, NULL);
    if (!quest_rows.dirty && quest_rows.y == local[1] && quest_rows.height == bounds[3] &&
        selected == quest_rows.selected) return;
    quest_rows.selected = selected;
    quest_rows.y = local[1];
    quest_rows.height = bounds[3];
    quest_rows.dirty = 0;
    int budget = 8;
    for (int i = 0; i < n; ++i) {
        int slot = search_ui.applied ? search_ui.order[i] : i;
        if (search_ui.applied && i >= search_ui.quest_matches) break;
        void *row = quest_rows.child(content, i);
        if (!row || search_ui.object_class(row) != k_rect) continue;
        float box[4];
        quest_rows.rect(row, box);
        quest_rows.position(row, world);
        quest_rows.local(view, world, local);
        float bottom = local[1] + box[1], h = box[3];
        // The badges overhang their button by up to a row.
        if (slot == selected || h <= 0 || (bottom + 2*h >= bounds[1] && bottom - h <= bounds[1] + bounds[3])) {
            quest_row_restore(slot, 1);
            continue;
        }
        if (quest_rows.hidden[slot]) continue;
        if (!budget) { quest_rows.dirty = 1; continue; }
        if (quest_rows.count(row) != 1) continue;
        void *contents = quest_rows.child(row, 0);
        void *go = contents && named(contents, "contents") ? filter_invoke(m_component_go, contents, NULL) : NULL;
        if (!go || !unboxed_bool(filter_invoke(m_active_self, go, NULL))) continue;
        uint32_t handle = search_ui.hold(go, 0);
        if (!handle) continue;
        uint8_t no = 0;
        if (filter_run(m_set_active, go, (void *[]){&no})) {
            quest_rows.hidden[slot] = handle;
            --budget;
        } else search_ui.release(handle);
    }
}
#else
// The desktop players hide the same "contents" children from their own scroll
// callback (reincomp's subquest-list.h). Watch for the ones they show again.
static struct {
    void *list;
    int count;
    float y;
    int64_t until;
    uint8_t off[FILTER_MAX];
} quest_seen;

static void quest_rows_watch(void *list, int count, int64_t now) {
    void *content = filter_ref(filter_ref(list, "_darkScrollRect"), "_content");
    if (!content || count > FILTER_MAX || search_ui.object_class(content) != k_rect || !FIELD(content,16,void *)) {
        quest_seen.list = NULL;
        return;
    }
    if (quest_seen.list != list || quest_seen.count != count) {
        memset(&quest_seen, 0, sizeof quest_seen);
        quest_seen.list = list;
        quest_seen.count = count;
        quest_seen.until = now + 5000;  // the list hides its first rows after two seconds
    }
    static Method *anchored;
    if (!anchored) anchored = find_method(k_rect, "get_anchoredPosition", 0, NULL);
    void *place = filter_invoke(anchored, content, NULL);
    float y = place ? FIELD(place, 20, float) : quest_seen.y;
    if (y != quest_seen.y) quest_seen.until = now + 500;
    quest_seen.y = y;
    if (now > quest_seen.until) return;
    void *boxed = filter_invoke(m_child_count, content, NULL);
    if (!boxed || FIELD(boxed,16,int) != count) return;
    for (int i = 0; i < count; ++i) {
        if (search_ui.applied && i >= search_ui.quest_matches) break;
        int slot = search_ui.applied ? search_ui.order[i] : i, first = 0;
        void *row = filter_invoke(m_child, content, (void *[]){&i});
        void *one = row ? filter_invoke(m_child_count, row, NULL) : NULL;
        if (!one || FIELD(one,16,int) != 1) continue;
        void *go = filter_invoke(m_component_go, filter_invoke(m_child, row, (void *[]){&first}), NULL);
        if (!go) continue;
        int on = unboxed_bool(filter_invoke(m_active_self, go, NULL));
        if (on && quest_seen.off[slot]) quest_badges_replay(go);
        quest_seen.off[slot] = !on;
    }
}
#endif
