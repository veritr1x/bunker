// Unity UI looks up components through a few pooled lists, for every layout,
// material, clipping and touch step, and each lookup costs time in proportion
// to the list's capacity. A page with many rows grows a list to tens of
// thousands of places (26,313 after Subquests) and it stays that size, so
// every menu is slow until the game restarts. Give the free lists a small
// capacity again, in every scene: a page can also be left for the field or a
// battle. Included by in_game_filter.h; Unity's main thread only.
#define UI_LIST_LARGE 256
static struct {
    void *(*class_of)(void *type);           // il2cpp_class_from_system_type
    void (*static_get)(void *field, void *out);
    void (*class_init)(void *klass);
    void *pool;                              // ListPool<Component>.s_ListPool
    int looked;
    int64_t next;
} ui_lists;

static void ui_lists_look_up(void) {
    ui_lists.looked = 1;
    void *pool = find_class("UnityEngine.UI", "ListPool`1"), *component = find_class("UnityEngine", "Component");
    void *system = find_class("System", "Type");
    if (!ui_lists.class_of || !ui_lists.static_get || !ui_lists.class_init || !search_ui.assign || !pool || !component || !system) return;
    void *open = type_of(pool), *args = il2cpp.array_new(system, 1);
    if (!open || !args) return;
    search_ui.assign(args, &FIELD(args, 32, void *), type_of(component));
    void *type = filter_invoke(find_method(search_ui.object_class(open), "MakeGenericType", 1, NULL), open, (void *[]){args});
    void *klass = type ? ui_lists.class_of(type) : NULL;
    if (klass) ui_lists.class_init(klass);  // its static fields may not exist before
    ui_lists.pool = klass ? il2cpp.class_get_field_from_name(klass, "s_ListPool") : NULL;
}

static void ui_lists_tick(int64_t now) {
    if (now < ui_lists.next) return;
    ui_lists.next = now + 200;
    if (!ui_lists.looked) ui_lists_look_up();
    if (!ui_lists.pool) return;
    void *pool = NULL;
    ui_lists.static_get(ui_lists.pool, &pool);
    // Only the lists nobody is using are on the pool's stack.
    void *stack = filter_ref(pool, "m_Stack"), *array = filter_ref(stack, "_array");
    int free_lists = stack ? filter_number(stack, "_size") : 0;
    if (!array || free_lists > (int)array_length(array)) return;
    for (int i = 0; i < free_lists; ++i) {
        void *list = array_item(array, i);
        if (array_length(filter_ref(list, "_items")) < UI_LIST_LARGE || filter_number(list, "_size") != 0) continue;
        int32_t small = 16;
        filter_invoke(find_method(search_ui.object_class(list), "set_Capacity", 1, NULL), list, (void *[]){&small});
    }
}

static void ui_lists_frame(void) {
    struct timespec now;
#if defined(_WIN32)
    timespec_get(&now, TIME_UTC);
#else
    clock_gettime(CLOCK_MONOTONIC, &now);
#endif
    ui_lists_tick(now.tv_sec * 1000LL + now.tv_nsec / 1000000);
}
