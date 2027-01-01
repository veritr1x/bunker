// A line of the story spoken again, from the log in the game.
//
// - While the log is open the story is paused, and with it the game's own
//   source of voices (AudioManager._audioSourceVoice), in the middle of a line
//   that goes on afterwards. So the voice plays from a source of this file's
//   own. It is put in the same group of the game's mixer, where the player's
//   volume for voices works, and is as loud as the game plays them.
// - The game loads the voice as it loads all of its sounds
//   (FactoryAudioClip), by the path story_log.c kept. It counts who uses one:
//   what is given back here stays while the scene needs it. Loading takes some
//   frames. Its task is not waited for: the clip is looked for each frame.
// - A voice that is no longer wanted when it comes is given back then.
// - The game plays a sound of its own for a voice it does not have, so it is
//   asked for that first.
// If anything is missing no voice plays, and the log is as it is without them.
#include "story_voice.h"

#include "story_log_format.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define WAIT 20.f    // seconds until a voice that does not come is given up
#define STARTS .5f   // for so long a source may not say yet that it plays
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
    void (*field_static_get_value)(void *field, void *value);
    void *(*class_get_type)(void *klass);
    void *(*type_get_object)(void *type);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
    void *(*object_new)(void *klass);
    void *(*string_new)(const char *text);
    uint32_t (*gchandle_new)(void *object, int pinned);
    void (*gchandle_free)(uint32_t handle);
} il2cpp;

static void (*report)(const char *message);
static int looked_up;  // 0 not yet, 1 found, -1 missing
static void *k_gameobject, *k_source, *k_manager, *f_volume;
static Method *m_factory, *m_exists, *m_load, *m_loaded, *m_give_back, *m_find, *m_ctor, *m_add, *m_destroy, *m_get_group, *m_set_group,
    *m_set_volume, *m_set_clip, *m_play, *m_stop, *m_playing;
static size_t f_voice;

static struct Asked {
    char path[STORY_LOG_VOICE];  // "": free
    float since;
} asked[4], *wanted;
static void *object, *source;  // they play
static uint32_t object_handle, source_handle;
static float started;

static void say(const char *message) { if (report) report(message); }

static void *find_class(const char *ns, const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), ns, name);
        if (klass) return klass;
    }
    return NULL;
}

static int look_up(void) {
#define CLASS(var, ns, name) void *var = find_class(ns, name); if (!var) { say("Story voices: missing class " ns "." name); return -1; }
#define METHOD(var, klass, name, args) if (!(var = il2cpp.class_get_method_from_name(klass, name, args))) { say("Story voices: missing method " #klass "." name); return -1; }
    CLASS(k_factory, "Dark", "FactoryAudioClip") CLASS(k_voices, "Dark.Calculator", "CalculatorAudio") CLASS(k_mixer, "Dark.Audio", "AudioManager")
    CLASS(k_object, "UnityEngine", "Object") CLASS(k_game, "UnityEngine", "GameObject") CLASS(k_audio, "UnityEngine", "AudioSource")
    METHOD(m_factory, k_factory, "get_Instance", 0)
    METHOD(m_exists, k_factory, "IsAssetExists", 1) METHOD(m_load, k_factory, "CreateAssetWithPath", 2)
    METHOD(m_loaded, k_voices, "GetVoiceClip", 1) METHOD(m_give_back, k_factory, "DisposeAssetWithKey", 1)
    METHOD(m_ctor, k_game, ".ctor", 1) METHOD(m_add, k_game, "AddComponent", 1) METHOD(m_destroy, k_object, "Destroy", 1)
    METHOD(m_find, k_object, "FindObjectOfType", 1)
    METHOD(m_get_group, k_audio, "get_outputAudioMixerGroup", 0) METHOD(m_set_group, k_audio, "set_outputAudioMixerGroup", 1)
    METHOD(m_set_volume, k_audio, "set_volume", 1) METHOD(m_set_clip, k_audio, "set_clip", 1) METHOD(m_play, k_audio, "Play", 0) METHOD(m_stop, k_audio, "Stop", 0)
    METHOD(m_playing, k_audio, "get_isPlaying", 0)
#undef CLASS
#undef METHOD
    void *voice = il2cpp.class_get_field_from_name(k_mixer, "_audioSourceVoice");
    f_volume = il2cpp.class_get_field_from_name(k_mixer, "VoiceVolume");
    if (!voice || !f_volume) {
        say("Story voices: the game's own voices are not as expected");
        return -1;
    }
    f_voice = il2cpp.field_get_offset(voice);
    k_manager = k_mixer;
    k_gameobject = k_game;
    k_source = k_audio;
    say("Story voices: ready");
    return 1;
}

static int ready(void) {
    if (!looked_up) looked_up = il2cpp.domain_get ? look_up() : -1;
    return looked_up > 0;
}

/** Calls the game. 0 when it threw. */
static int call(Method *method, void *on, void **args, void **result) {
    void *exception = NULL, *value = il2cpp.runtime_invoke(method, on, args, &exception);
    if (result) *result = exception ? NULL : value;
    return !exception;
}

static int alive(void *of) { return of && FIELD(of, 16, void *); }  // not destroyed by Unity

static void *type_of(void *klass) { return il2cpp.type_get_object(il2cpp.class_get_type(klass)); }

/** FactoryAudioClip: what loads and keeps the game's sounds. */
static void *sounds(void) {
    void *factory = NULL;
    call(m_factory, NULL, NULL, &factory);
    return alive(factory) ? factory : NULL;
}

int story_voice_has(const char *path) {
    void *factory = *path && ready() ? sounds() : NULL, *has = NULL;
    return factory && call(m_exists, factory, (void *[]){il2cpp.string_new(path)}, &has) && has && FIELD(has, 16, uint8_t);
}

static void give_back(struct Asked *a) {
    void *factory = sounds();
    if (factory) call(m_give_back, factory, (void *[]){il2cpp.string_new(a->path)}, NULL);
    a->path[0] = 0;
}

// The garbage collector does not see this file's pointers: a handle keeps each object.
static void *kept(void *value, uint32_t *handle) {
    if (*handle) il2cpp.gchandle_free(*handle);
    *handle = value ? il2cpp.gchandle_new(value, 0) : 0;
    return value;
}

void story_voice_stop(void) {
    if (object) {
        if (alive(source)) call(m_stop, source, NULL, NULL);
        if (alive(object)) call(m_destroy, NULL, (void *[]){object}, NULL);
        object = kept(NULL, &object_handle);
        source = kept(NULL, &source_handle);
        if (wanted) give_back(wanted);
    }
    wanted = NULL;  // one that is still on its way is given back when it comes
}

int story_voice_play(const char *path) {
    story_voice_stop();
    if (strlen(path) >= STORY_LOG_VOICE || !story_voice_has(path)) return 0;
    struct Asked *a = NULL;
    for (size_t i = 0; i < sizeof asked / sizeof *asked; i++) {
        if (!strcmp(asked[i].path, path)) {  // on its way from an earlier tap
            wanted = &asked[i];
            return 1;
        }
        if (!asked[i].path[0]) a = &asked[i];
    }
    if (!a) return 0;
    void *never = NULL;  // CancellationToken.None
    if (!call(m_load, sounds(), (void *[]){il2cpp.string_new(path), &never}, NULL)) return 0;
    strcpy(a->path, path);
    a->since = 0;
    wanted = a;
    return 1;
}

static int start(void *clip, float now) {
    void *manager = NULL, *group = NULL, *made = NULL;
    call(m_find, NULL, (void *[]){type_of(k_manager)}, &manager);
    void *games = alive(manager) ? FIELD(manager, f_voice, void *) : NULL;
    if (!alive(games) || !call(m_get_group, games, NULL, &group) || !group || !(made = il2cpp.object_new(k_gameobject))) return 0;
    float volume = 0;
    il2cpp.field_static_get_value(f_volume, &volume);
    object = kept(made, &object_handle);
    started = now;
    return call(m_ctor, object, (void *[]){il2cpp.string_new("story_voice")}, NULL) &&
           call(m_add, object, (void *[]){type_of(k_source)}, &made) &&
           (source = kept(made, &source_handle)) && call(m_set_group, source, (void *[]){group}, NULL) &&
           call(m_set_volume, source, (void *[]){&volume}, NULL) && call(m_set_clip, source, (void *[]){clip}, NULL) && call(m_play, source, NULL, NULL);
}

int story_voice_frame(float now) {
    if (looked_up <= 0) return STORY_VOICE_SILENT;
    for (size_t i = 0; i < sizeof asked / sizeof *asked; i++) {
        struct Asked *a = &asked[i];
        if (!a->path[0] || (a == wanted && object)) continue;
        if (!a->since) a->since = now;
        void *clip = NULL;
        call(m_loaded, NULL, (void *[]){il2cpp.string_new(a->path)}, &clip);
        if (alive(clip)) {
            if (a != wanted) {
                give_back(a);
            } else if (!start(clip, now)) {
                say("Story voices: this one cannot be played");
                if (!object) give_back(a);
                story_voice_stop();
            }
        } else if (now - a->since > WAIT) {
            say("Story voices: one did not come");
            a->path[0] = 0;
            if (a == wanted) wanted = NULL;
        }
    }
    if (!wanted) return STORY_VOICE_SILENT;
    if (!object) return STORY_VOICE_LOADING;
    void *playing = NULL;
    if (now - started < STARTS || (alive(source) && call(m_playing, source, NULL, &playing) && playing && FIELD(playing, 16, uint8_t)))
        return STORY_VOICE_PLAYING;
    story_voice_stop();
    return STORY_VOICE_SILENT;
}

int story_voice_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) { looked_up = -1; return -1; }
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name) LOAD(class_get_method_from_name)
    LOAD(class_get_field_from_name) LOAD(field_get_offset) LOAD(field_static_get_value) LOAD(class_get_type) LOAD(type_get_object)
    LOAD(runtime_invoke) LOAD(object_new) LOAD(string_new) LOAD(gchandle_new) LOAD(gchandle_free)
#undef LOAD
    return 0;
}
