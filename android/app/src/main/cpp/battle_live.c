// Live battle values for the second screen (Android only).
//
// A two-screen handheld shows Bunker's second screen beside the running game
// (SecondScreenActivity, a process of its own). Its Battle tab draws the
// fight's HP, cooldowns and wave from a file this code writes: the game works
// battles out on the device, so nothing else knows them.
//
// - Called from Battle Mods' hook (battle_mods.c: after the battle HUD's own
//   Update, each frame, in every kind of battle) with the battle's record.
// - Nothing is read unless the second screen is open: its marker file
//   (saves/second.on) is looked for at most once a second.
// - While it is open the battle is walked as Battle Mods walks it, through
//   the game's own read accessors (Dark.Game.TurnBattle.Field*, one argument:
//   the record), at most every 500 ms, and written as one line of JSON
//   (battle_live_format.c) to saves/battle.now: a temporary file, then rename,
//   so a reader never sees half a line.
// - The file is removed when there is no battle, when the marker goes, and by
//   a watching thread when no frame has come for two seconds (the HUD is gone
//   with the battle's scene, or the game is in the background).
// This only reads the game: no value of a battle is changed here. If anything
// is missing nothing is written; an exception from the game stops the reading
// for that battle. Every finding is one log line.
#include "battle_live.h"

#include "battle_live_format.h"
#include "battle_mods_settings.h"

#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define WRITE_EVERY_MS 500
#define MARKER_EVERY_MS 1000
#define QUIET_MS 2000

typedef struct { void *pointer; } Method;

static struct {
    void *(*domain_get)(void);
    void **(*domain_get_assemblies)(void *domain, size_t *count);
    void *(*assembly_get_image)(void *assembly);
    void *(*class_from_name)(void *image, const char *ns, const char *name);
    Method *(*class_get_method_from_name)(void *klass, const char *name, int args);
    void *(*runtime_invoke)(Method *method, void *object, void **args, void **exception);
} il2cpp;

static struct {
    Method *teams, *player_party_hash, *wave, *waves, *end, *paused;  // FieldBattle
    Method *team_parties, *team_id;                                   // FieldTeam
    Method *party_actors, *party_hash;                                // FieldParty
    Method *alive, *status, *skill, *data;                            // FieldActor
    Method *hp, *max_hp;                                              // FieldActorStatus
    Method *active_skills;                                            // FieldActorSkill
    Method *cooltime, *max_cooltime;                                  // FieldSkill
} game;

static void (*report)(const char *message);
static char marker_path[1024], target_path[1024], temporary_path[1040];
static int looked_up;  // 0 not yet, 1 found, -1 missing
static void *failed;   // the battle the game threw in: not read again

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;  // the file, between Unity's thread and the watcher
static int written;                                       // the file is there
static long long last_tick;

static void say(const char *message) {
    if (report) report(message);
}

static long long steady_ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (long long)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static long long unix_ms(void) {
    struct timeval now;
    gettimeofday(&now, NULL);
    return (long long)now.tv_sec * 1000 + now.tv_usec / 1000;
}

static void drop(void) {
    pthread_mutex_lock(&lock);
    if (written) {
        unlink(target_path);
        written = 0;
    }
    pthread_mutex_unlock(&lock);
}

// --- The game ------------------------------------------------------------------

static void *find_class(const char *name) {
    size_t count = 0;
    void **assemblies = il2cpp.domain_get_assemblies(il2cpp.domain_get(), &count);
    for (size_t i = 0; i < count; i++) {
        void *klass = il2cpp.class_from_name(il2cpp.assembly_get_image(assemblies[i]), "Dark.Game.TurnBattle", name);
        if (klass) return klass;
    }
    return NULL;
}

static int missing;

static Method *find(void *klass, const char *name, int args) {
    Method *m = klass ? il2cpp.class_get_method_from_name(klass, name, args) : NULL;
    if (!m && !missing) {
        char line[200];
        snprintf(line, sizeof line, "Battle live: missing %s; no live battle values for the second screen", name);
        say(line);
        missing = 1;
    }
    return m;
}

static int look_up(void) {
    void *battle = find_class("FieldBattle"), *team = find_class("FieldTeam"), *party = find_class("FieldParty");
    void *actor = find_class("FieldActor"), *status = find_class("FieldActorStatus");
    void *actor_skill = find_class("FieldActorSkill"), *skill = find_class("FieldSkill");
    game.teams = find(battle, "FieldTurnBattleBattleListParameterTeam", 1);
    game.player_party_hash = find(battle, "FieldTurnBattleCurrentPlayerDeckPartyHash", 1);
    game.wave = find(battle, "FieldTurnBattleWaveNumber", 1);
    game.waves = find(battle, "FieldTurnBattleWaveCapacity", 1);
    game.end = find(battle, "FieldTurnBattleEndType", 1);
    game.paused = find(battle, "FieldTurnBattleIsGamePaused", 1);
    game.team_parties = find(team, "FieldTurnBattleTeamOwnParameterParties", 1);
    game.team_id = find(team, "FieldTurnBattleTeamOwnTeamId", 1);
    game.party_actors = find(party, "FieldTurnBattlePartyActors", 1);
    game.party_hash = find(party, "FieldTurnBattlePartyPartyHash", 1);
    game.alive = find(actor, "FieldTurnBattleActorIsAlive", 1);
    game.status = find(actor, "FieldTurnBattleActorStatus", 1);
    game.skill = find(actor, "FieldTurnBattleActorSkill", 1);
    game.data = find(actor, "FieldTurnBattleActorDataActor", 1);
    game.hp = find(status, "FieldTurnBattleActorStatusDynamicCurrentHp", 1);
    game.max_hp = find(status, "FieldTurnBattleActorStatusDynamicHp", 1);
    game.active_skills = find(actor_skill, "FieldTurnBattleActorSkillParameterActiveSkillContainer", 1);
    game.cooltime = find(skill, "FieldTurnBattleSkillDynamicCurrentCooltime", 1);
    game.max_cooltime = find(skill, "FieldTurnBattleSkillDynamicMaxCooltime", 1);
    if (!missing) say("Battle live: ready");
    return missing ? -1 : 1;
}

static int threw;  // in this reading

static void *call(Method *m, void *record) {
    if (threw || !record) return NULL;
    void *exception = NULL, *args[] = {record};
    void *result = il2cpp.runtime_invoke(m, NULL, args, &exception);
    if (exception) {
        threw = 1;
        return NULL;
    }
    return result;
}

/** A boxed int's or bool's value (the object header is two pointers); fallback when absent. */
static int32_t unbox(void *boxed, int32_t fallback) { return boxed ? *(int32_t *)((uint8_t *)boxed + 16) : fallback; }
/** A reference-type id's int (PartyHash._hash, at the first field). */
static int32_t id_of(void *object, int32_t fallback) { return object ? *(int32_t *)((uint8_t *)object + 16) : fallback; }

/** The List<DataStructure> a ListParameter* object holds in its first field: its items (an array, elements from
 * +32) and size; 0 when absent. */
static int wrapped_list(void *wrapper, uint8_t **items) {
    uint8_t *list = wrapper ? *(uint8_t **)((uint8_t *)wrapper + 16) : NULL;
    if (!list) return 0;
    *items = *(uint8_t **)(list + 16);
    return *items ? *(int32_t *)(list + 24) : 0;
}
static void *item(uint8_t *items, int i) { return *(void **)(items + 32 + 8 * i); }

/** A System.String as UTF-8 (length at +16, UTF-16 from +20). */
static void text_of(void *string, char *out, size_t size) {
    out[0] = 0;
    if (!string) return;
    int32_t length = *(int32_t *)((uint8_t *)string + 16);
    if (length > 0 && length < 4096) battle_live_utf8((const unsigned short *)((uint8_t *)string + 20), length, out, size);
}

/** One fighter. 0 when it is not one to show: not there, or a filler slot. */
static int read_actor(void *actor, int party, BattleLiveActor *out) {
    void *status = call(game.status, actor);
    if (!status) return 0;
    int32_t hp = unbox(call(game.hp, status), -1), max = unbox(call(game.max_hp, status), -1);
    if (threw || hp < 0 || max <= 0 || battle_mods_is_filler(max)) return 0;
    memset(out, 0, sizeof *out);
    out->hp = hp;
    out->max = max;
    out->alive = unbox(call(game.alive, actor), 0) & 0xff ? 1 : 0;
    uint8_t *data = call(game.data, actor);  // DataBattleActor: CharacterId at 0x38, CharacterName at 0x40, ActorName at 0x30
    if (data) {
        out->character = *(int32_t *)(data + 0x38);
        text_of(*(void **)(data + 0x40), out->name, sizeof out->name);
        if (!out->name[0]) text_of(*(void **)(data + 0x30), out->name, sizeof out->name);
    }
    if (!party) return 1;
    void *record = call(game.skill, actor);
    uint8_t *container = call(game.active_skills, record);
    uint8_t *dict = container ? *(uint8_t **)(container + 16) : NULL;  // ListParameterSkill.skills
    uint8_t *entries = dict ? *(uint8_t **)(dict + 24) : NULL;         // Dictionary.entries
    int count = dict ? *(int32_t *)(dict + 32) : 0;                    // Dictionary.count
    for (int e = 0; entries && e < count && out->skill_count < BATTLE_LIVE_SKILLS && !threw; e++) {
        uint8_t *entry = entries + 32 + 24 * e;  // hashCode, next, key, value
        void *skill = *(int32_t *)entry >= 0 ? *(void **)(entry + 16) : NULL;
        if (!skill) continue;
        int32_t cool = unbox(call(game.cooltime, skill), -1), most = unbox(call(game.max_cooltime, skill), -1);
        if (cool < 0 || most < 0) continue;
        out->skills[out->skill_count].cool = cool;
        out->skills[out->skill_count].max = most;
        out->skill_count++;
    }
    return 1;
}

#define MAX_PARTIES 16

/** The battle now. 0, or -1 when it is not set up yet or the game threw. */
static int read_battle(void *battle, BattleLive *out) {
    memset(out, 0, sizeof *out);
    threw = 0;
    out->wave = unbox(call(game.wave, battle), 0);
    out->waves = unbox(call(game.waves, battle), 0);
    out->end = unbox(call(game.end, battle), 0);
    out->paused = unbox(call(game.paused, battle), 0) & 0xff ? 1 : 0;
    // The player's party is the one with the battle's CurrentPlayerDeckPartyHash; when none has it, the team
    // whose id is 1 (as Battle Mods decides it).
    void *hash_object = call(game.player_party_hash, battle);
    int32_t player_hash = id_of(hash_object, 0);
    struct { void *party; int by_hash, team; } parties[MAX_PARTIES];
    BattleLiveSeen seen = {0};
    int party_count = 0, matched = 0, opponents_alive = 0;
    uint8_t *teams;
    int team_count = wrapped_list(call(game.teams, battle), &teams);
    if (threw || team_count < 2) return -1;
    for (int t = 0; t < team_count && !threw; t++) {
        void *team = item(teams, t);
        if (!team) continue;
        int32_t team_id = id_of(call(game.team_id, team), -1);
        uint8_t *list;
        int count = wrapped_list(call(game.team_parties, team), &list);
        for (int p = 0; p < count && party_count < MAX_PARTIES && !threw; p++) {
            void *party = item(list, p);
            if (!party) continue;
            void *party_hash = call(game.party_hash, party);
            int by_hash = battle_mods_same_party(hash_object != NULL, player_hash, party_hash != NULL, id_of(party_hash, 0));
            matched |= by_hash;
            parties[party_count].party = party;
            parties[party_count].by_hash = by_hash;
            parties[party_count].team = team_id;
            party_count++;
        }
    }
    for (int p = 0; p < party_count && !threw; p++) {
        int mine = matched ? parties[p].by_hash : parties[p].team == 1;
        uint8_t *actors;
        int count = wrapped_list(call(game.party_actors, parties[p].party), &actors);
        for (int a = 0; a < count && !threw; a++) {
            void *actor = item(actors, a);
            // The game keeps the same fighters in each wave's party: each is read once.
            if (!actor || battle_live_seen(&seen, actor)) continue;
            if (mine && out->party_count < BATTLE_LIVE_PARTY) {
                if (read_actor(actor, 1, &out->party[out->party_count])) out->party_count++;
            } else if (!mine) {
                BattleLiveActor other, *into = out->enemy_count < BATTLE_LIVE_ENEMIES ? &out->enemies[out->enemy_count] : &other;
                if (!read_actor(actor, 0, into)) continue;
                if (into->alive) opponents_alive++;
                if (into != &other) out->enemy_count++;
            }
        }
    }
    // Every opponent counts for the end, also those past the ones shown.
    out->end = battle_live_end(out->end, out->wave, out->waves, opponents_alive);
    return threw ? -1 : 0;
}

// --- The file --------------------------------------------------------------------

static void write_state(const BattleLive *state) {
    char line[BATTLE_LIVE_JSON];
    int length = battle_live_format(state, line, sizeof line);
    if (length < 0) return;
    FILE *file = fopen(temporary_path, "w");
    if (!file) return;
    int ok = fwrite(line, 1, (size_t)length, file) == (size_t)length;
    ok = fclose(file) == 0 && ok;
    pthread_mutex_lock(&lock);
    if (ok && rename(temporary_path, target_path) == 0) written = 1;
    else unlink(temporary_path);
    pthread_mutex_unlock(&lock);
}

void battle_live_tick(void *battle) {
    static long long marker_checked, last_write;
    static int marker_on;
    if (!target_path[0] || !il2cpp.runtime_invoke) return;
    long long now = steady_ms();
    pthread_mutex_lock(&lock);
    last_tick = now;
    pthread_mutex_unlock(&lock);
    if (!marker_checked || now - marker_checked >= MARKER_EVERY_MS) {
        marker_on = access(marker_path, F_OK) == 0;
        marker_checked = now;
    }
    if (!marker_on || !battle) {
        drop();
        if (!battle) failed = NULL;
        return;
    }
    if (battle == failed || (last_write && now - last_write < WRITE_EVERY_MS)) return;
    if (!looked_up) looked_up = look_up();
    if (looked_up < 0) return;
    last_write = now;
    BattleLive state;
    if (read_battle(battle, &state)) {
        if (threw) {
            say("Battle live: the game refused a read; no live values for this battle");
            failed = battle;
            drop();
        }
        return;  // not set up yet: nothing to show
    }
    state.t = unix_ms();
    write_state(&state);
}

/** Removes the file when no battle frame has come for two seconds. */
static void *watch(void *unused) {
    (void)unused;
    for (;;) {
        usleep(500000);
        pthread_mutex_lock(&lock);
        if (written && steady_ms() - last_tick > QUIET_MS) {
            unlink(target_path);
            written = 0;
        }
        pthread_mutex_unlock(&lock);
    }
    return NULL;
}

void battle_live_paths(const char *marker, const char *target) {
    if (!marker || !target || strlen(marker) >= sizeof marker_path || strlen(target) >= sizeof target_path) return;
    snprintf(marker_path, sizeof marker_path, "%s", marker);
    snprintf(target_path, sizeof target_path, "%s", target);
    snprintf(temporary_path, sizeof temporary_path, "%s.part", target);
}

int battle_live_init(void *(*resolve)(const char *name), void (*log)(const char *message)) {
    report = log;
    if (!target_path[0]) return 0;
    unlink(target_path);  // one left by a game that was closed mid-fight
    unlink(temporary_path);
#define LOAD(name) if (!(*(void **)&il2cpp.name = resolve("il2cpp_" #name))) { il2cpp.runtime_invoke = NULL; return -1; }
    LOAD(domain_get) LOAD(domain_get_assemblies) LOAD(assembly_get_image) LOAD(class_from_name)
    LOAD(class_get_method_from_name) LOAD(runtime_invoke)
#undef LOAD
    pthread_t thread;
    if (pthread_create(&thread, NULL, watch, NULL)) {
        il2cpp.runtime_invoke = NULL;
        return -1;
    }
    pthread_detach(thread);
    return 0;
}
