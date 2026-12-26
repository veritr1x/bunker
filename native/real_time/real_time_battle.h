#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include "../mods/mod_quickbar.h"

namespace bunker::battle {

// All times are in battle updates (30 Hz normal, 60 Hz at double speed). The native player
// can run zero, one or several of these between two samples of desktop input.
using Id = uint32_t;
constexpr int maxActors = 16;
constexpr int windup = 36, invulnerable = 20, dodgeRecovery = 48, dashDuration = 10;
constexpr int inputBuffer = 20;
constexpr int maxActions = 3;
// A switch this close to an enemy's strike covers the fighter who leaves.
constexpr int assistLead = 8, assistShown = 24;
constexpr int comboGap = 90, supportWindow = 75;

// An enemy's regular attack comes in three kinds. A quick one gives a
// shorter warning and a shorter rest, a heavy one a longer warning and rest.
enum class Strike : uint8_t { Normal, Quick, Heavy };
constexpr Strike strike(Id id,int attacks) {
    // Every enemy opens with a plain attack, then follows its own order.
    const int turn=attacks ? int((id+attacks)%3) : 0;
    return turn==2 ? Strike::Heavy : turn==1 ? Strike::Quick : Strike::Normal;
}
// Later waves (pace 1 and 2) warn for a shorter time.
constexpr int lead(Strike kind,int pace) {
    const int base=windup-4*pace;
    return kind==Strike::Quick ? base*3/4 : kind==Strike::Heavy ? base*5/4 : base;
}

// Dark.Generated.Type.AttributeType and WeaponType, as the game numbers them.
enum class Affinity : uint8_t { Unknown, Dark, Fire, Light, None, Water, Wind };
constexpr int advantage(Affinity mine,Affinity theirs) {
    constexpr auto beats=[](Affinity a,Affinity b) {
        return (a==Affinity::Fire && b==Affinity::Wind) || (a==Affinity::Wind && b==Affinity::Water) ||
               (a==Affinity::Water && b==Affinity::Fire) || (a==Affinity::Light && b==Affinity::Dark) ||
               (a==Affinity::Dark && b==Affinity::Light);
    };
    return beats(mine,theirs) ? 1 : beats(theirs,mine) ? -1 : 0;
}
enum class Weapon : uint8_t { Unknown, Sword, Spear, Greatsword, Fist, Staff, Gun };
constexpr Weapon weaponOf(int type) { return type>=1 && type<=6 ? Weapon(type) : Weapon::Unknown; }

enum class Story : uint32_t {
    Main=1, Sub=2, Event=3, Arena=4, Content=5, Extra=6, BigHunt=7,
    Portal=8, CharacterViewer=9, SideStory=10
};

constexpr bool supported(Story story, unsigned battleType, bool master, bool repeat, bool tutorial) {
    if (battleType!=1 || !master || repeat || tutorial) return false;
    return story==Story::Main || story==Story::Sub || story==Story::Event ||
           story==Story::Extra || story==Story::SideStory;
}

struct Input {
    bool attack = false, held = false, dodge = false, cancel = false;
    int change = 0;
    bool cycle = false, pad = false;
    unsigned techniques = 0;
};

// Values crossing the boundary to the desktop player. No managed references.
struct Display {
    unsigned wave = 0;
    int slot = 0;
    int warning = -1;
    int dodgeLeft = 0;
    int dashLeft = 0;
    int evadeLeft = 0;
    bool ready = false, buffered = false, guarded = false, canSwitch = true;
    Id player = 0, target = 0, threat = 0;
    int health = 0, targetHealth = 0, portrait = 0;
    bool attacking = false, pad = false;
    uint8_t partyMask = 0, partySize = 0;
    bool cleared = false;
    QuickBar bar{};
    Strike threatKind = Strike::Normal;
    // The run of hits, how the fighter's affinity meets the target's (1, 0
    // or -1) and whether a switch has just covered a fighter.
    int combo = 0, edge = 0;
    bool assist = false;
};

struct Actor {
    Id id = 0;
    int slot = 0, agility = 1000;
    bool ally = false, active = false, busy = false;
};

struct Roster {
    std::array<Actor, maxActors> members{};
    int count = 0;
    const Actor *find(Id id) const {
        for (int i=0; i<count; ++i)
            if (members[i].id == id) return &members[i];
        return nullptr;
    }
    // Both BattleAllySkillPresenter and BattleAllyCostumeSkillPresenter use
    // the outside two of three indices for a two-person party. Their indices
    // are different from the actor's party order in that layout.
    int presenter(Id current) const {
        const auto *owner = find(current);
        if (!owner || !owner->ally) return 0;
        int size = 0;
        for (int i=0; i<count; ++i) if (members[i].ally) ++size;
        if (size == 1) return 3;
        if (size == 2) return owner->slot == 1 ? 3 : 1;
        return owner->slot;
    }

    // The game's order is stable even as actors cross the screen. Keep a
    // manual selection until it dies, then lock onto the next living enemy.
    Id enemy(Id current, bool cycle) const {
        const Actor *a = find(current);
        if (a && !a->ally && a->active && !cycle) return current;
        const int start = a ? int(a - members.data()) + 1 : 0;
        for (int i=0; i<count; ++i) {
            const auto &candidate = members[(start+i)%count];
            if (!candidate.ally && candidate.active) return candidate.id;
        }
        return 0;
    }

    // The leader is centred, with actors two and three on either side.
    // Follow the visible portraits for both the pips and previous/next.
    static int column(int slot) { return slot==2 ? 0 : slot==1 ? 1 : 2; }

    Id neighbour(Id current, int direction) const {
        const auto self = find(current);
        if (!self || !direction) return 0;
        Id next = 0;
        int nearest = 4;
        for (int i=0; i<count; ++i) {
            const auto &a = members[i];
            if (!a.ally || !a.active || a.id == current) continue;
            const int distance = (3 + direction * (column(a.slot) - column(self->slot))) % 3;
            if (distance > 0 && distance < nearest) {
                nearest = distance;
                next = a.id;
            }
        }
        return next;
    }
};

struct Clock {
    Id id = 0;
    // Keep a successful dodge on the attacker's windup/flow. A second
    // attacker can start before the first finishes a delayed multi-hit skill.
    std::array<Id,3> dodgedBy{};
    int flows = 0;
    bool ally = false, basic = false;
    int readyAt = 0, manualAt = 0, dodgeAt = -dodgeRecovery, evadedAt = -60;
    int attacks = 0;
    Strike kind = Strike::Normal;
};

struct Battle {
    int tick = 0;
    Id control = 0, incoming = 0, preparing = 0;
    int strikeAt = 0, nextWarning = 0, nextStart = 0, bufferedUntil = 0;
    // Later waves press harder: 0, 1 or 2.
    int pace = 0;
    // The locked target, and the controlled fighter's weapon and affinity edge against it.
    Id focus = 0;
    int edge = 0;
    Weapon weapon = Weapon::Unknown;
    int combo = 0, comboAt = -comboGap;
    bool surge = false;
    int actedAt = -supportWindow, assistAt = -dodgeRecovery;
    std::array<Clock,maxActors> clocks{};

    Clock *clock(Id id) {
        for (auto &c : clocks) if (id && c.id == id) return &c;
        return nullptr;
    }

    void select(Id id) {
        if (control != id) {
            // A newly controlled companion should not inherit the AI's
            // much longer delay between basic attacks.
            if (auto *c = clock(id)) c->readyAt = std::min(c->readyAt,c->manualAt);
            control = id;
            bufferedUntil = 0;
        }
    }

    // The skill computers share a target workspace until playback begins.
    // Serialize preparation, but let separate animations run concurrently.
    void reserve(Id id) {
        if (auto *c = clock(id)) {
            c->basic = false;
            ++c->flows;
        }
        preparing = id;
    }

    bool exchanging(Id source, Id target) {
        auto *a = clock(source);
        auto *b = clock(target);
        return a && b && a->ally!=b->ally && a->flows==1 && b->flows==1 && a->basic && b->basic;
    }

    void playing(Id id) {
        if (id == preparing) preparing = 0;
    }

    void release(Id id) {
        playing(id);
        if (auto *c = clock(id); c && c->flows) {
            --c->flows;
            if (!c->flows) c->dodgedBy = {};
        }
    }

    bool evading(Id id) {
        auto *c = clock(id);
        return c && tick - c->dodgeAt < invulnerable;
    }

    bool guarded(Id attacker, Id target) {
        auto *c = clock(attacker);
        return target && c && std::find(c->dodgedBy.begin(),c->dodgedBy.end(),target)!=c->dodgedBy.end();
    }

    bool avoids(Id attacker, Id target) {
        return evading(target) || guarded(attacker,target);
    }

    void advance(const Roster &roster, Id selected, int elapsed) {
        tick += elapsed;
        select(selected);
        for (auto &c : clocks)
            if (c.id && !roster.find(c.id)) c = {};
        for (int i=0; i<roster.count; ++i) {
            const auto &a = roster.members[i];
            if (clock(a.id)) continue;
            for (auto &c : clocks) if (!c.id) {
                c.id = a.id;
                c.ally = a.ally;
                c.readyAt = a.ally ? (a.id == selected ? 0 : 18 + a.slot*6) : windup + a.slot*4;
                break;
            }
        }
        const auto *enemy = roster.find(incoming);
        if (!enemy || !enemy->active) incoming = 0;
        for (auto &c : clocks)
            if (c.id != incoming && !c.flows) c.dodgedBy = {};
        if (tick-comboAt > comboGap) combo = 0;
        if (!incoming && tick >= nextWarning) {
            int earliest = tick + windup + 1;
            for (int i=0; i<roster.count; ++i) {
                const auto &a = roster.members[i];
                if (!a.active || a.ally || a.busy) continue;
                const auto &c = *clock(a.id);
                if (!c.flows && c.readyAt < earliest) {
                    incoming = a.id;
                    earliest = c.readyAt;
                }
            }
            if (auto *c = clock(incoming)) {
                c->kind = strike(incoming,c->attacks);
                strikeAt = tick + lead(c->kind,pace);
            }
        }
    }

    // A switch just before a strike takes the fighter who leaves out of its
    // way, covers the one who steps in and lets that fighter attack at once.
    bool assist(Id from) {
        auto *attacker = clock(incoming);
        auto *c = clock(control);
        if (!attacker || !c || !from || from==control || tick-assistAt < dodgeRecovery ||
            strikeAt-tick > assistLead || guarded(incoming,from)) return false;
        for (Id id : {from,control})
            for (auto &actor : attacker->dodgedBy) if (!actor || actor==id) {
                actor = id;
                break;
            }
        assistAt = tick;
        c->readyAt = std::min(c->readyAt,tick);
        return true;
    }
    bool assisted() const { return tick-assistAt < assistShown; }

    // The game works out a skill's hits when the skill starts. Count the
    // controlled fighter's, and end the run when that fighter is hit.
    void landed(Id from,Id to) {
        auto *source = clock(from), *victim = clock(to);
        if (!source || !victim || source->ally == victim->ally) return;
        if (to == control) combo = 0;
        if (from != control) return;
        if (tick-comboAt > comboGap) combo = 0;
        comboAt = tick;
        // Every fifth hit in a row halves the next rest. A staff or a gun
        // needs only four.
        const int step = weapon==Weapon::Staff || weapon==Weapon::Gun ? 4 : 5;
        if (++combo%step == 0) surge = true;
    }

    // A queued hostile skill outranks the next basic attack. Keep any
    // visible warning and the dodge already timed against it.
    void announce(Id id) {
        if (incoming == id) return;
        if (!incoming) strikeAt = tick + windup;
        else if (auto *c = clock(incoming)) {
            if (auto *next = clock(id)) next->dodgedBy = c->dodgedBy;
            c->dodgedBy = {};
        }
        if (auto *next = clock(id)) next->kind = Strike::Normal;
        incoming = id;
    }

    bool input(const Input &keys) {
        auto *c = clock(control);
        if (keys.cancel || !c) {
            bufferedUntil = 0;
            return false;
        }
        if (keys.dodge && tick - c->dodgeAt >= dodgeRecovery) {
            c->dodgeAt = tick;
            if (auto *attacker = clock(incoming); attacker && strikeAt-tick < invulnerable) {
                for (auto &actor : attacker->dodgedBy) if (!actor || actor==control) {
                    actor = control;
                    break;
                }
            }
            bufferedUntil = 0;
            return true;
        }
        if (keys.attack) bufferedUntil = tick + inputBuffer;
        if (keys.held) bufferedUntil = std::max(bufferedUntil,tick);
        return false;
    }

    bool canAttack(const Actor &a) {
        auto *c = clock(a.id);
        return c && !c->flows && a.active && !a.busy && c->readyAt <= tick && tick - c->dodgeAt >= dashDuration;
    }

    bool buffered() const { return bufferedUntil && tick<=bufferedUntil; }

    // A decision is provisional until the game successfully dequeues a slot.
    Id choose(const Roster &r, int running, Id queued = 0) {
        if (preparing || running >= maxActions) return 0;
        const auto *enemy = r.find(incoming);
        if (!queued && enemy && tick >= nextStart && tick >= strikeAt && canAttack(*enemy)) return incoming;
        auto *player = r.find(control);
        if (player && control!=queued && buffered() && canAttack(*player)) return control;
        // Space out AI starts. Keep one slot available when the player
        // is free, so a press can go straight into preparation.
        if (queued || tick < nextStart || (running>=maxActions-1 && player && !clock(control)->flows)) return 0;
        Id candidate = 0;
        int earliest = tick+1;
        for (int i=0; i<r.count; ++i) {
            const auto &a = r.members[i];
            if (!a.ally || a.id == control || !canAttack(a)) continue;
            const int at = clock(a.id)->readyAt;
            if (at < earliest) {
                earliest = at;
                candidate = a.id;
            }
        }
        return candidate;
    }

    void started(const Actor &a, bool basic=true) {
        auto *c = clock(a.id);
        if (!c) return;
        c->basic = basic;
        const int base = a.id == control ? 46 : (a.ally ? 126 : 140);
        const int agility = std::clamp(a.agility,700,1500);
        int rest = base*1000/agility;
        if (!a.ally) {
            if (basic) {
                if (c->kind == Strike::Heavy) rest = rest*5/4;
                if (c->kind == Strike::Quick) rest = rest*4/5;
                ++c->attacks;
            }
            // The locked target presses the fighter in front of it. The
            // others wait a little longer for their turn.
            rest = rest*(100-10*pace)/100;
            if (focus) rest = a.id == focus ? rest*85/100 : rest*110/100;
        } else if (a.id == control) {
            actedAt = tick;
            if (weapon == Weapon::Fist) rest = rest*85/100;
            if (surge) rest /= 2;
            surge = false;
        } else if (tick-actedAt < supportWindow) {
            // Companions leave room while the player is attacking.
            rest = rest*14/10;
        }
        c->readyAt = tick + rest;
        c->manualAt = tick + 46000/agility;
        nextStart = tick + 9;
        if (a.id == control) bufferedUntil = 0;
        if (a.id == incoming) {
            incoming = 0;
            nextWarning = tick + 15;
        }
    }

    Display display(const Roster &r, unsigned wave, int running=0, Id queued=0) {
        auto *a = r.find(control);
        auto *c = clock(control);
        if (!a || !c) return {};
        const int since = tick - c->dodgeAt;
        Display d{wave, a->slot, incoming ? std::max(0,strikeAt-tick) : -1,
                std::max(0,dodgeRecovery-since), std::max(0,dashDuration-since),
                std::max(0,16+c->evadedAt-tick),
                canAttack(*a) && !preparing && running<maxActions && queued!=control,
                buffered(), guarded(incoming,control), r.neighbour(control,1)!=0};
        d.player = control;
        d.threat = incoming;
        d.portrait = r.presenter(control);
        d.attacking = c->flows != 0;
        if (auto *enemy = clock(incoming)) d.threatKind = enemy->kind;
        d.combo = combo;
        d.edge = edge;
        d.assist = assisted();
        for (int i=0;i<r.count;++i) {
            const auto &member = r.members[i];
            if (member.ally) ++d.partySize;
            if (member.ally && member.active && member.slot>=1 && member.slot<=3)
                d.partyMask |= uint8_t(1u << Roster::column(member.slot));
        }
        return d;
    }
};
} // namespace bunker::battle
