// The story's dialogue as it is shown, for the log in the game (story_hud.c
// reads the file): cutscenes, the Cage's radio messages, the storybooks'
// narration and speech balloons.
//
// - Every one of them shows its text through the game's EventMessageTextPlayer.
//   The player's hook on its Update hands that object over (story_log_text),
//   which copies a line the first time it is seen. It runs inside the game's
//   own code, so it reads memory and calls nothing.
// - A radio message gives each line a list of its own, so the index alone does
//   not tell a new line from the last one: the line's object and its text do.
// - The speaker's name is the label the game shows: the text player's own
//   speaker in a cutscene or a balloon, the message box's in the Cage
//   (TowerRadioMessageView), which its text player does not know. Labels are
//   filled in a moment after the text, so a line is written a few frames late.
//   Narration has no name.
// - A line that is spoken holds its AudioClip. The file keeps the path the game
//   loaded that clip by, for the log to play it again (story_voice.c): the
//   game's own table of loaded voices has it (FactoryAudioClip). The name in
//   the script alone would not do: for the main story the game adds the season
//   it is in at that moment.
// - The file is one line of JSON for each line (story_log_format.c), added at
//   the end, and cut to its newest part when the game starts.
#include "story_log.h"

#include "story_log_format.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>

#define KEEP_BYTES (128 * 1024)  // kept of a file grown past twice this: a long evening's dialogue
#define NAME_FRAMES 6            // a line waits this long for its speaker's label
#define PLAYERS 16               // the HUD has eight text players at once in a storybook
#define WAITING 8
#define FIELD(object, offset, type) (*(type *)((uint8_t *)(object) + (offset)))

typedef struct { void *pointer; } Method;

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*class_get_field_from_name)(void *klass, const char *name);
    size_t (*field_get_offset)(void *field);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*object_get_class)(void *object);  // these three only for the voices
    void (*field_static_get_value)(void *field, void *value);
    void (*runtime_class_init)(void *klass);
} il2cpp;

static size_t f_list, f_next, f_speaker, f_parameter, f_actor, f_text, f_label, f_label_text, f_view_player, f_view_label, f_alive;
static size_t f_clip, f_values, f_ids, f_map, f_entries, f_count;
static void *f_factory;   // FactoryAudioClip._instance
static void *factory;     // what it is, as of the last tick
static int voices;        // where it keeps its voices: 0 not yet known, 1 found, -1 missing
static void *k_radio;     // TowerRadioMessageView
static Method *m_find;    // Object.FindObjectsOfType
static void (*report)(const char *message);
static char target[1024];
static int looked_up;     // 0 not yet, 1 found, -1 missing

static struct Seen {
    void *player, *list, *line;  // only compared, never followed: the game may have freed them
    int next;                    // how many of the list's lines are taken
    uint32_t text;
    unsigned used;
} seen[PLAYERS];
static unsigned updates;

static struct Waiting {
    void *player;  // only compared
    int frames;    // 0: free
    unsigned order;
    StoryLine line;
} waiting[WAITING];
static unsigned taken;

static void say(const char *message) { if (report) report(message); }

static long long unix_ms(void) {
    struct timeval now;
    gettimeofday(&now, NULL);
    return (long long)now.tv_sec * 1000 + now.tv_usec / 1000;
}

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

static int offset(void *klass, const char *name, size_t *out) {
    void *field = klass ? il2cpp.class_get_field_from_name(klass, name) : NULL;
    if (field) *out = il2cpp.field_get_offset(field);
    return field != NULL;
}

static int look_up(void) {
    void *player = find_class("Dark.View.HeadUpDisplay.EventMessage", "EventMessageTextPlayer");
    void *parameter = find_class("Dark.View.HeadUpDisplay.EventMessage", "EventMessageTextParameter");
    void *text = find_class("Dark.Variable.UserInterface", "TextParameter");
    void *speaker = find_class("Dark.View.HeadUpDisplay.EventMessage", "EventMessageSpeaker");
    void *label = find_class("TMPro", "TMP_Text"), *object = find_class("UnityEngine", "Object");
    if (!offset(player, "_playingTextParameters", &f_list) || !offset(player, "_nextTextParameterIndex", &f_next) ||
        !offset(parameter, "TextParameter", &f_parameter) || !offset(text, "Text", &f_text)) {
        say("Story log: the game's text player is not as expected; no recent dialogue");
        return -1;
    }
    // Names are extra: without one of these the lines still come.
    if (!offset(player, "_eventMessageSpeaker", &f_speaker) || !offset(parameter, "SpeakerActorId", &f_actor) ||
        !offset(speaker, "_speakerNameText", &f_label) || !offset(label, "m_text", &f_label_text)) f_speaker = 0;
    k_radio = f_speaker ? find_class("Dark.View.HeadUpDisplay.RadioMessage", "TowerRadioMessageView") : NULL;
    m_find = object ? il2cpp.class_get_method_from_name(object, "FindObjectsOfType", 1) : NULL;
    if (!m_find || !offset(k_radio, "_eventMessageTextPlayer", &f_view_player) || !offset(k_radio, "_speakerNameText", &f_view_label) ||
        !offset(object, "m_CachedPtr", &f_alive)) k_radio = NULL;
    // So are the voices.
    void *clips = find_class("Dark", "FactoryAudioClip");
    f_factory = clips ? il2cpp.class_get_field_from_name(clips, "_instance") : NULL;
    if (!f_factory || !il2cpp.object_get_class || !il2cpp.field_static_get_value || !il2cpp.runtime_class_init ||
        !offset(text, "<VoiceClip>k__BackingField", &f_clip)) voices = -1;
    else il2cpp.runtime_class_init(clips);  // it has no static fields before
    say(f_speaker && k_radio ? "Story log: ready" : "Story log: ready, without every speaker's name");
    return 1;
}

/** Keeps track of the game's table of loaded voices. What it is made of is a generic class, so the objects themselves tell
    where their fields are. */
static void look_up_voices(void) {
    if (voices < 0) return;
    il2cpp.field_static_get_value(f_factory, &factory);
    if (voices || !factory) return;
    void *klass = il2cpp.object_get_class(factory);
    voices = -1;
    if (offset(klass, "_values", &f_values) && offset(klass, "_ids", &f_ids)) {
        void *table = FIELD(factory, f_values, void *), *map = NULL;
        if (table && offset(il2cpp.object_get_class(table), "_map", &f_map)) map = FIELD(table, f_map, void *);
        if (!table || (f_map && !map)) voices = 0;  // not made yet
        else if (map && offset(il2cpp.object_get_class(map), "entries", &f_entries) && offset(il2cpp.object_get_class(map), "count", &f_count)) voices = 1;
    }
    if (!voices) return;
    say(voices > 0 ? "Story log: lines keep their voices" : "Story log: the game's voices are not as expected; lines without them");
}

// A System.String: its length, then its UTF-16 text.
static int length_of(const void *string) { return string ? FIELD(string, 16, int32_t) : 0; }
static const uint16_t *text_of(const void *string) { return (const uint16_t *)((const uint8_t *)string + 20); }

static uint32_t hash(const void *string) {
    uint32_t value = 2166136261u;
    for (int i = 0, n = length_of(string); i < n; i++) value = (value ^ text_of(string)[i]) * 16777619u;
    return value;
}

/** Fills in the name a label shows. */
static void name_from(void *label, StoryLine *line) {
    const void *name = label ? FIELD(label, f_label_text, void *) : NULL;
    if (length_of(name) > 0) line->who_length = story_log_take(line->who, STORY_LOG_NAME, text_of(name), length_of(name));
}

static int same(const void *a, const void *b) {
    return a == b || (a && b && length_of(a) == length_of(b) && !memcmp(text_of(a), text_of(b), 2 * (size_t)length_of(a)));
}

/** Looks through one of the table's dictionaries: for a value, and gives its key, or for a key, and gives its value. */
static const void *look_in(size_t dictionary, const void *value, const void *key) {
    const void *table = FIELD(factory, dictionary, void *), *map = table ? FIELD(table, f_map, void *) : NULL;
    const uint8_t *entries = map ? FIELD(map, f_entries, void *) : NULL;
    size_t count = entries ? (size_t)FIELD(map, f_count, int32_t) : 0;
    if (!count || count > FIELD(entries, 24, size_t)) return NULL;
    // Dictionary<TKey, TValue>.Entry: the hash, below 0 in a free one, the next entry's index, the key and the value.
    for (const uint8_t *entry = entries + 32; count--; entry += 24) {
        if (FIELD(entry, 0, int32_t) < 0) continue;
        const void *its_key = FIELD(entry, 8, void *), *its_value = FIELD(entry, 16, void *);
        if (value ? its_value == value : same(its_key, key)) return value ? its_key : its_value;
    }
    return NULL;
}

/** Fills in the path of the voice that is spoken with a line. */
static void voice_from(const void *clip, StoryLine *line) {
    line->voice[0] = 0;
    if (voices < 1 || !factory || !clip) return;
    const void *key = look_in(f_values, clip, NULL), *path = key ? look_in(f_ids, NULL, key) : NULL;
    if (path) story_log_take_voice(line->voice, text_of(path), length_of(path));
}

static struct Seen *seen_of(void *player) {
    struct Seen *longest = seen;  // not updated for the longest time
    for (int i = 0; i < PLAYERS; i++) {
        if (seen[i].player == player) return &seen[i];
        if (updates - seen[i].used > updates - longest->used) longest = &seen[i];
    }
    memset(longest, 0, sizeof *longest);
    longest->player = player;
    return longest;
}

static void write_line(struct Waiting *w) {
    static char json[STORY_LOG_JSON];
    int length = story_log_format(&w->line, json, sizeof json);
    w->frames = 0;
    FILE *file = length > 0 ? fopen(target, "ab") : NULL;
    if (!file) return;
    fwrite(json, 1, (size_t)length, file);
    fclose(file);
}

/** The line taken first of those that have waited this long. */
static struct Waiting *oldest(int frames) {
    struct Waiting *found = NULL;
    for (int i = 0; i < WAITING; i++)
        if (waiting[i].frames >= frames && (!found || waiting[i].order < found->order)) found = &waiting[i];
    return found;
}

static void take(void *player, void *parameter) {
    void *inner = parameter ? FIELD(parameter, f_parameter, void *) : NULL;
    const void *text = inner ? FIELD(inner, f_text, void *) : NULL;
    if (length_of(text) <= 0 || !story_log_worth(text_of(text), length_of(text))) return;
    struct Waiting *w = oldest(1);
    for (int i = 0; i < WAITING; i++)
        if (!waiting[i].frames) { w = &waiting[i]; break; }
    if (w->frames) write_line(w);  // no room: the oldest goes now
    w->player = player;
    w->frames = 1;
    w->order = ++taken;
    w->line.t = unix_ms();
    w->line.who_length = 0;
    w->line.text_length = story_log_take(w->line.text, STORY_LOG_TEXT, text_of(text), length_of(text));
    voice_from(voices > 0 ? FIELD(inner, f_clip, void *) : NULL, &w->line);
}

void story_log_text(void *player) {
    if (looked_up != 1 || !player) return;
    void *list = FIELD(player, f_list, void *);
    int next = FIELD(player, f_next, int32_t);
    // List<T>: its array and its length; an array's items start at 32.
    void *items = list ? FIELD(list, 16, void *) : NULL;
    if (!items || next < 1 || next > FIELD(list, 24, int32_t)) return;
    void **lines = (void **)((uint8_t *)items + 32), *line = lines[next - 1];
    void *inner = line ? FIELD(line, f_parameter, void *) : NULL;
    if (!inner) return;
    updates++;
    struct Seen *s = seen_of(player);
    s->used = updates;
    uint32_t text = hash(FIELD(inner, f_text, void *));
    if (s->line != line || s->text != text || s->list != list || s->next != next) {
        // One that came and went between two updates is taken too.
        for (int i = s->list == list && s->next < next ? s->next : 0; i < next; i++) take(player, lines[i]);
        s->list = list;
        s->line = line;
        s->text = text;
        s->next = next;
    }
    // The label still shows the last speaker when nobody is named for this line.
    void *speaker = f_speaker && FIELD(line, f_actor, int32_t) ? FIELD(player, f_speaker, void *) : NULL;
    if (!speaker) return;
    for (int i = 0; i < WAITING; i++)
        if (waiting[i].frames && waiting[i].player == player) name_from(FIELD(speaker, f_label, void *), &waiting[i].line);
}

/** The Cage's message box names its speaker itself: the box whose text player this is. */
static void name_from_radio(struct Waiting *w) {
    if (!k_radio) return;
    void *exception = NULL, *args[] = {il2cpp.type_get_object(il2cpp.class_get_type(k_radio))};
    uint8_t *views = il2cpp.runtime_invoke(m_find, NULL, args, &exception);
    if (exception || !views) return;
    size_t count = FIELD(views, 24, size_t);
    for (size_t i = 0; i < count; i++) {
        void *view = ((void **)(views + 32))[i];
        if (!view || !FIELD(view, f_alive, void *) || FIELD(view, f_view_player, void *) != w->player) continue;
        name_from(FIELD(view, f_view_label, void *), &w->line);
        return;
    }
}

void story_log_tick(void) {
    if (!target[0] || looked_up < 0) return;
    if (!looked_up && (looked_up = look_up()) < 0) return;
    look_up_voices();
    for (struct Waiting *w; (w = oldest(NAME_FRAMES));) {
        if (!w->line.who_length) name_from_radio(w);
        write_line(w);
    }
    for (int i = 0; i < WAITING; i++)
        if (waiting[i].frames) waiting[i].frames++;
}

/** Cuts a file that has grown to its newest lines. */
static void trim(void) {
    FILE *file = fopen(target, "rb");
    if (!file) return;
    char *kept = NULL;
    size_t length = 0;
    if (fseek(file, 0, SEEK_END) == 0 && ftell(file) > 2 * KEEP_BYTES && fseek(file, -KEEP_BYTES, SEEK_END) == 0 && (kept = malloc(KEEP_BYTES)))
        length = fread(kept, 1, KEEP_BYTES, file);
    fclose(file);
    char *start = length ? memchr(kept, '\n', length) : NULL;  // the first line is cut through
    if (start && (file = fopen(target, "wb"))) {
        start++;
        fwrite(start, 1, length - (size_t)(start - kept), file);
        fclose(file);
    }
    free(kept);
}

int story_log_init(void *(*resolve)(const char *name), void (*log)(const char *message), const char *path) {
    report = log;
    if (!path || strlen(path) >= sizeof target) return -1;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) return -1;
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(class_get_type) LOAD(type_get_object) LOAD(runtime_invoke)
#undef LOAD
    *(void **)&il2cpp.object_get_class = resolve("il2cpp_object_get_class");
    *(void **)&il2cpp.field_static_get_value = resolve("il2cpp_field_static_get_value");
    *(void **)&il2cpp.runtime_class_init = resolve("il2cpp_runtime_class_init");
    snprintf(target, sizeof target, "%s", path);
    trim();
    return 0;
}
