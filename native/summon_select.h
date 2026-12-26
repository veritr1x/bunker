// The Select box beside "1 time" on Bunker's All in One.
//
// The server draws only from what the player chose, and Summons Details has
// the page to choose on (service/bunker_all_in_one_pick.go). The box opens it
// as the Rates button does, and says what the choice is. It is a copy of the
// "1 time" button, so it has the game's own frame, lettering, press animation
// and size. The copy is a child of the summon screen and goes away with it.
//
// Its two lines come from all-in-one.txt in the save folder, which the server
// writes as Summons opens and at each choice. A game playing on another
// computer's server has no such file: the box then says only "Select".
//
// Included by in_game_filter.h, whose summon-screen poll drives it. On
// Unity's thread only.
#include <sys/stat.h>

#define ALL_IN_ONE 9800001
#ifdef FILTER_TAP_ADDRESS
#define SELECT_TAP_ADDRESS FILTER_TAP_ADDRESS  // the desktop players call tap() through the guest
#else
#define SELECT_TAP_ADDRESS ((void *)tap)
#endif

static char select_label_path[4096];

/** The save folder; before the game starts. A label left there is from an earlier game. */
void bunker_select_directory(const char *folder) {
    if (!folder || (size_t)snprintf(select_label_path, sizeof select_label_path, "%s/all-in-one.txt", folder) >= sizeof select_label_path) {
        select_label_path[0] = 0;
        return;
    }
    remove(select_label_path);
}

static struct {
    Method *rates, *size, *position, *set_position;
    uint32_t box, page;       // GC handles; Unity may have destroyed the objects
    void *title, *label;      // the box's texts, alive while the box is
    int64_t stamp;            // the label file the box shows
    int ready, shown, settle;
} select_box;

static void *select_target(uint32_t handle) {
    void *object = handle ? search_ui.target(handle) : NULL;
    return object && FIELD(object, 16, void *) ? object : NULL;  // Object.m_CachedPtr: 0 once destroyed
}

static int select_setup(void) {
    if (select_box.ready) return select_box.ready > 0;
    select_box.ready = -1;
    void *rect = find_class("UnityEngine", "RectTransform");
    select_box.rates = find_method(search_ui.summons, "OpenGachaRate", 0, NULL);
    select_box.position = find_method(rect, "get_anchoredPosition", 0, NULL);
    select_box.set_position = find_method(rect, "set_anchoredPosition", 1, NULL);
    if (!select_box.rates || !select_box.position || !select_box.set_position || !search_ui.hold || !search_ui.target ||
        !search_ui.release || !search_ui.assign) {
        say("All in One: this game lacks what the Select box needs");
        return 0;
    }
    select_box.ready = 1;
    return 1;
}

static void select_text(void *text, const char *value) {
    if (text) filter_invoke(m_set_text, text, (void *[]){il2cpp.string_new(value)});
}

// One line in the box's width, however long the name: it shrinks to six tenths
// of the button's lettering, then ends in "…".
static void select_one_line(void *text) {
    void *tmp = find_class("TMPro", "TMP_Text");
    Method *get = find_method(tmp, "get_fontSize", 0, NULL), *most = find_method(tmp, "set_fontSizeMax", 1, NULL),
           *least = find_method(tmp, "set_fontSizeMin", 1, NULL), *fit = find_method(tmp, "set_enableAutoSizing", 1, NULL),
           *wrap = find_method(tmp, "set_enableWordWrapping", 1, NULL), *over = find_method(tmp, "set_overflowMode", 1, NULL),
           *margin = find_method(tmp, "set_margin", 1, NULL);
    void *size = get ? filter_invoke(get, text, NULL) : NULL;
    if (!size || !most || !least || !fit || !wrap || !over || !margin) return;
    float large = FIELD(size, 16, float), small = large * .6f;
    float wider[4] = {-large * .5f, 0, -large * .5f, 0};  // the price's place is narrower than its dark band
    uint8_t yes = 1, no = 0;
    int ellipsis = 1;  // TextOverflowModes.Ellipsis
    filter_invoke(margin, text, (void *[]){wider});
    filter_invoke(wrap, text, (void *[]){&no});
    filter_invoke(over, text, (void *[]){&ellipsis});
    filter_invoke(most, text, (void *[]){&large});
    filter_invoke(least, text, (void *[]){&small});
    filter_invoke(fit, text, (void *[]){&yes});
}

// The label file's two lines, when it changed.
static void select_read_label(void) {
    struct stat info;
    int found = select_label_path[0] && !stat(select_label_path, &info);
    int64_t stamp = found ? (int64_t)info.st_mtime * 1000003 + info.st_size : 1;
    char text[256] = "";
    FILE *file = found ? fopen(select_label_path, "rb") : NULL;
    if (file) {
        size_t n = fread(text, 1, sizeof text - 1, file);
        text[n] = 0;
        fclose(file);
        for (size_t i = 0; i < n; i++) stamp = stamp * 31 + (uint8_t)text[i];  // two choices within a second
    }
    if (stamp == select_box.stamp) return;
    select_box.stamp = stamp;
    char *label = strchr(text, '\n');
    if (label) {
        *label++ = 0;
        label[strcspn(label, "\r\n")] = 0;
    }
    const char *title = "Select", *none = "…";
#if defined(__ANDROID__) || defined(BUNKER_GAME_REGION)
    if (bunker_game_japanese) title = "選択";
#endif
    select_text(select_box.title, label && text[0] ? text : title);
    select_text(select_box.label, label && *label ? label : none);
}

// The place a button has among its parent's children.
static int select_index(void *parent, void *child) {
    void *count = filter_invoke(m_child_count, parent, NULL);
    int n = count ? FIELD(count, 16, int) : 0;
    for (int i = 0; i < n; i++)
        if (filter_invoke(m_child, parent, (void *[]){&i}) == child) return i;
    return -1;
}

static void select_hide_part(void *button, const char *field) {
    uint8_t no = 0;
    void *part = filter_ref(button, field);
    void *go = part ? filter_invoke(m_component_go, part, NULL) : NULL;
    if (go) filter_invoke(m_set_active, go, (void *[]){&no});
}

static void *select_make(void *view) {
    void *single = filter_ref(view, "_singleButtonGameObject"), *ten = filter_ref(view, "_continuousButtonGameObject");
    void *script = filter_ref(view, "_singleGachaDrawButton");
    void *from = single ? filter_invoke(m_go_tr, single, NULL) : NULL;
    void *beside = ten ? filter_invoke(m_go_tr, ten, NULL) : NULL;
    void *parent = from ? filter_invoke(m_parent, from, NULL) : NULL;
    if (!parent || !beside || !script) return NULL;
    void *box = filter_invoke(m_instantiate, NULL, (void *[]){single});
    void *transform = box ? filter_invoke(m_go_tr, box, NULL) : NULL;
    if (!transform) return NULL;
    uint8_t no = 0;
    filter_invoke(m_set_parent, transform, (void *[]){parent, &no});
    filter_invoke(m_set_name, box, (void *[]){il2cpp.string_new("bunker_select")});
    int index = select_index(parent, from);
    if (index >= 0) filter_invoke(m_sibling, transform, (void *[]){&index});
    // The row places its buttons itself when it is a layout group; otherwise
    // the box goes as far to the left of "1 time" as "10 times" is to its right.
    void *row = filter_invoke(m_component_go, parent, NULL);
    if (row && !filter_invoke(m_get_component, row, (void *[]){type_of(k_layout)})) {
        void *a = filter_invoke(select_box.position, from, NULL), *b = filter_invoke(select_box.position, beside, NULL);
        if (a && b) {
            float at[2] = {2 * FIELD(a, 16, float) - FIELD(b, 16, float), 2 * FIELD(a, 20, float) - FIELD(b, 20, float)};
            filter_invoke(select_box.set_position, transform, (void *[]){at});
        }
    }
    void *klass = search_ui.object_class(script);
    void *scripts = filter_invoke(m_components, box, (void *[]){type_of(klass), &(uint8_t){1}, &(uint8_t){1}, &(uint8_t){1}, &no, NULL});
    void *copy = array_length(scripts) ? array_item(scripts, 0) : NULL;
    void *button = filter_ref(copy, "_darkButton");
    select_box.title = filter_ref(copy, "_buttonText");
    select_box.label = filter_ref(copy, "_priceFreeText");
    void *action = button && select_box.title && select_box.label ? il2cpp.object_new(k_action) : NULL;
    if (!action) {
        filter_invoke(m_set_active, box, (void *[]){&no});
        say("All in One: the draw button is not as expected; no Select box");
        select_box.ready = -1;
        return NULL;
    }
    select_hide_part(copy, "_largeBadge");
    select_one_line(select_box.title);
    select_one_line(select_box.label);
    FIELD(action, f_method_ptr, void *) = SELECT_TAP_ADDRESS;
    search_ui.assign(action, &FIELD(action, f_target, void *), box);
    FIELD(action, f_method, void *) = m_on_tap_help;
    filter_invoke(m_register_tap, button, (void *[]){action});
    select_box.stamp = 0;
    select_box.shown = -1;
    return box;
}

/** Every poll of the summon screen: page is its presenter. */
static void select_tick(void *page) {
    if (!page || !select_setup()) return;
    void *gacha = filter_ref(page, "_selectedGacha"), *view = filter_ref(page, "_view");
    void *single = filter_ref(view, "_singleButtonGameObject");
    int show = gacha && filter_number(gacha, "<GachaId>k__BackingField") == ALL_IN_ONE && single &&
               unboxed_bool(filter_invoke(m_active_self, single, NULL));
    void *box = select_target(select_box.box);
    if (box && select_target(select_box.page) != page) box = NULL;  // a new summon screen
    if (!box) {
        // The game dresses "1 time" for the summon just after selecting it: copy it once it says FREE.
        if (!show) select_box.settle = 0;
        if (!show || ++select_box.settle < 4) return;
        if (select_box.box) search_ui.release(select_box.box);
        if (select_box.page) search_ui.release(select_box.page);
        select_box.box = select_box.page = 0;
        select_box.settle = 0;
        if (!(box = select_make(view))) return;
        select_box.box = search_ui.hold(box, 0);
        select_box.page = search_ui.hold(page, 0);
    }
    if (show != select_box.shown) {
        uint8_t on = (uint8_t)show;
        filter_invoke(m_set_active, box, (void *[]){&on});
        select_box.shown = show;
    }
    if (show) select_read_label();
}

/** tap(): whether the tap was the box's. */
static int select_tap(void *target) {
    void *box = select_box.box ? select_target(select_box.box) : NULL;
    if (!box || target != box) return 0;
    void *page = select_target(select_box.page);
    if (page && filter_active(page)) filter_invoke(select_box.rates, page, NULL);
    return 1;
}
