// Chapter and Dark Memory boxes use the one-ticket phase for all three
// buttons. Unity sizes the buttons from tickets alone. When the box has
// fewer prizes, the server hides both multiples and sends the safe count
// in EachMaxExecCount. Keep the game's own confirmation, cost and animation.
static int chapter_stock(void *gacha) {
    if (filter_number(gacha, "<GachaLabelType>k__BackingField") != 3 ||
        filter_number(gacha, "<GachaModeType>k__BackingField") != 3) return -1;
    uint8_t *hidden = filter_field(gacha, "<IsHideMultipleDrawButtonBoxGacha>k__BackingField");
    if (!hidden || !*hidden) return -1;
    int count;
    void *phases = filter_array(filter_ref(gacha, "<GachaPricePhase>k__BackingField"), &count);
    void *phase = phases && count ? array_item(phases, 0) : NULL;
    int *limit = filter_field(phase, "<EachMaxExecCount>k__BackingField");
    return limit ? *limit : -1;
}

// A long sequence always asks for ten per request while tickets last. Only
// the short button can send a final partial ten as one request.
static int chapter_batch(int left, int longer) {
    if (left < 2 || left >= 100) return 0;
    if (longer) return left >= 20 ? left / 10 * 10 : 0;
    return left < 10 ? left : 10;
}

static void chapter_button(void *page, void *view, void *phase, int left, int longer) {
    int amount = chapter_batch(left, longer);
    if (!amount) return;
    int *exec = filter_field(page, longer ? "_longContinuousExecCount" : "_continuousExecCount");
    void *button = filter_ref(view, longer ? "_longContinuousButtonGameObject" : "_continuousButtonGameObject");
    if (!button || !exec || unboxed_bool(filter_invoke(m_active_self, button, NULL))) return;
    Method *set = find_method(search_ui.object_class(view),
        longer ? "SetDataLongContinuousButton" : "SetDataContinuousButton", 4, NULL);
    int reset = 1; // GachaAutoResetType.None
    if (!filter_run(set, view, (void *[]){&reset, phase, &amount, NULL})) return;
    *exec = amount;
    filter_invoke(m_set_active, button, (void *[]){&(uint8_t){1}});
}

static void summon_stock_tick(void *page) {
    if (!search_ui.hold || !search_ui.target || !search_ui.release) return;
    // Summon Again repeats the original confirmation, even if the last
    // result has already reduced the box below that amount.
    static uint32_t disabled;
    void *result = filter_ref(page, "_boxgachaProductionResultPresenter");
    uint8_t *open = filter_field(result, "<IsOpen>k__BackingField");
    void *again = NULL;
    if (open && *open) {
        int left = chapter_stock(filter_ref(result, "_nextGacha"));
        if (left >= 0 && left < filter_number(result, "_maxExecCount"))
            again = filter_ref(filter_ref(result, "_view"), "_onemoreButton");
    }
    void *old = select_target(disabled);
    if (disabled && (!old || old != again)) {
        if (old) filter_invoke(m_set_is_enable, old, (void *[]){&(uint8_t){1}});
        search_ui.release(disabled);
        disabled = 0;
    }
    if (again && unboxed_bool(filter_invoke(m_is_enable, again, NULL))) {
        if (!disabled) disabled = search_ui.hold(again, 0);
        if (disabled) filter_invoke(m_set_is_enable, again, (void *[]){&(uint8_t){0}});
    }
    if (!page || (open && *open)) return;
    void *gacha = filter_ref(page, "_selectedGacha");
    int left = chapter_stock(gacha);
    if (left < 2) return;
    void *phase = filter_ref(page, "_continuousGachaPricePhase");
    if (filter_number(phase, "<EachMaxExecCount>k__BackingField") != left) return;
    void *view = filter_ref(page, "_view");
    if (!view) return;
    chapter_button(page, view, phase, left, 0);
    chapter_button(page, view, phase, left, 1);
}
