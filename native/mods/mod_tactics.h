#pragma once
// Both adapters use their own native Battle and Roster. This layer can
// prioritize eligible actors and suggest inputs. It never creates orders,
// selects invalid targets, or advances a cooldown until a dequeue succeeds.
#include "../real_time/real_time_battle.h"
#include "mod_session.h"
#include "mod_techniques.h"
#include <filesystem>
#include <fstream>

namespace bunker::battle {
struct Tactics {
    Techniques techniques;
    struct Rule {
        int side=0, slot=0, wave=0, after=0, hp=100, every=1;
        int priority=0, recovery=0, cue=0, action=0, target=0;
        int minimum=1, state=-1, next=-1, until=0, lead=5;
        bool read(std::istream &in,bool stateful) {
            return (in>>side>>slot>>wave>>after>>hp>>every>>priority>>recovery>>cue>>action>>target) &&
                side>=0 && side<=2 && slot>=0 && slot<=16 && wave>=0 && wave<=65535 &&
                after>=0 && after<=1000000 && hp>=1 && hp<=100 && every>=1 && every<=100 &&
                priority>=-100 && priority<=100 && (!recovery || (recovery>=10 && recovery<=1800)) &&
                (!cue || (side==2 && cue>=10 && cue<=180)) && action>=0 && action<=3 &&
                target>=0 && target<=4 && (!side || (!action && !target)) &&
                (!stateful || ((in>>minimum>>state>>next>>until>>lead) &&
                  minimum>=1 && minimum<=hp && state>=-1 && state<=255 && next>=-1 && next<=255 &&
                  (!until || (until>after && until<=1000000)) && lead>=0 && lead<=20 &&
                  (lead==5 || (action&2))));
        }
    };
    struct State { Id id=0; int count=0, hp=100, stage=0; };
    std::array<Rule,64> rules{};
    std::array<State,maxActors> turns{};
    int size=0, wave=0;
    bool manualTarget=false, needsHP=false, scoped=false;

    void load(const std::filesystem::path &folder) {
        *this={};
        if (folder.empty()) return;
        techniques.load(folder);
        std::istringstream stream(reincomp::local::read(folder/"external-tactics.conf",512*1024));
        int count=0;
        std::string magic;
        if (!(stream>>magic>>count) || (magic!="RTA1" && magic!="RTA2" && magic!="RTA3") ||
            count<1 || count>(magic=="RTA1"?64:4096)) return;
        int selected=0,active=-1;
        bool specific=false;
        for (int i=0;i<count;++i) {
            int quest=0;
            if (magic!="RTA1" && (!(stream>>quest) || quest<0)) return;
            Rule rule;
            if (!rule.read(stream,magic=="RTA3")) return;
            if (quest && active<0) active=reincomp::local::activeQuest(folder);
            if (quest && quest!=active) continue;
            // A quest's own policy takes precedence over global defaults.
            if (quest && !specific) { selected=0; specific=true; }
            if (specific && !quest) continue;
            if (selected>=int(rules.size())) return;
            rules[selected++]=rule;
        }
        if (!(stream>>std::ws).eof()) return;
        size=selected;
        scoped=specific;
        for (int i=0;i<size;++i) {
            needsHP|=rules[i].minimum>1 || rules[i].hp!=100 || rules[i].target==1 || rules[i].target==2;
        }
    }

    State *state(Id id) {
        if (id) for (auto &s:turns) if (s.id==id) return &s;
        return nullptr;
    }
    Rule match(const Battle &fight,const Actor &a) {
        if (!size) return {};
        auto *s=state(a.id);
        if (!s) return {};
        int side=!a.ally?2:a.id==fight.control?0:1;
        for (int i=0;i<size;++i) {
            const auto &rule=rules[i];
            if (rule.side==side && (!rule.wave || rule.wave==wave) &&
                (!rule.slot || rule.slot==a.slot) && fight.tick>=rule.after &&
                (!rule.until || fight.tick<rule.until) && (rule.state<0 || rule.state==s->stage) &&
                s->hp>=rule.minimum && s->hp<=rule.hp && (s->count+1)%rule.every==0) return rule;
        }
        return {};
    }

    template<class Health>
    void advance(Battle &fight,const Roster &r,Id focus,int elapsed,unsigned number,Health health) {
        Id previous=fight.incoming;
        fight.advance(r,focus,elapsed);
        if (!size) return;
        wave=int(number);
        for (auto &s:turns) if (s.id && !r.find(s.id)) s={};
        for (int i=0;i<r.count;++i) {
            const auto &a=r.members[i];
            auto *s=state(a.id);
            if (!s) for (auto &slot:turns) if (!slot.id) {
                slot.id=a.id;
                s=&slot;
                break;
            }
            if (s && needsHP && a.active) s->hp=std::clamp(health(a.id),1,100);
        }
        // Preserve an existing telegraph through the whole windup.
        if (!fight.incoming || previous==fight.incoming) return;
        auto *selected=r.find(fight.incoming);
        if (!selected) return;
        Rule best=match(fight,*selected);
        for (int i=0;i<r.count;++i) {
            const auto &a=r.members[i];
            if (a.ally || !a.active || a.busy) continue;
            auto *clock=fight.clock(a.id);
            auto rule=match(fight,a);
            if (!clock || clock->flows || clock->readyAt>fight.tick+windup || rule.priority<=best.priority) continue;
            fight.incoming=a.id;
            best=rule;
        }
        if (best.cue) fight.strikeAt=std::max(fight.clock(fight.incoming)->readyAt,fight.tick+best.cue);
    }

    void announce(Battle &fight,const Actor &a) {
        bool fresh=!fight.incoming;
        fight.announce(a.id);
        if (fresh && size) {
            int cue=match(fight,a).cue;
            if (cue) fight.strikeAt=fight.tick+cue;
        }
    }

    void suggest(Battle &fight,const Roster &r,Input &input) {
        if (!size || input.cancel || input.techniques || techniques.index>=0) return;
        if (input.cycle) manualTarget=true;
        auto *self=r.find(fight.control);
        if (!self || !self->active) return;
        auto rule=match(fight,*self);
        int action=rule.action;
        int remaining=fight.strikeAt-fight.tick;
        if ((action&2) && fight.incoming && remaining>=0 && remaining<=rule.lead)
            input.dodge=true;
        if ((action&1) && !input.dodge && fight.canAttack(*self)) input.attack=true;
    }

    Id target(const Battle &fight,const Roster &r,Id current,bool cycle) {
        auto *self=r.find(fight.control);
        if (!size || cycle || manualTarget || !self) return r.enemy(current,cycle);
        int mode=match(fight,*self).target;
        if (!mode) return r.enemy(current,false);
        Id best=0;
        int score=0;
        for (int i=0;i<r.count;++i) {
            const auto &a=r.members[i];
            if (a.ally || !a.active) continue;
            auto *s=state(a.id);
            if (!s) continue;
            int rank=mode==1?-s->hp:mode==2?s->hp:mode==3?-a.slot:a.slot;
            if (!best || rank>score || (rank==score && current==a.id)) {
                best=a.id;
                score=rank;
            }
        }
        return best?best:r.enemy(current,false);
    }

    Id prefer(Battle &fight,const Roster &r,Id choice) {
        if (!size || !choice || choice==fight.control) return choice;
        auto *actor=r.find(choice);
        if (!actor || !actor->ally) return choice;
        int best=match(fight,*actor).priority;
        for (int i=0;i<r.count;++i) {
            const auto &a=r.members[i];
            if (!a.ally || a.id==fight.control || !fight.canAttack(a)) continue;
            int score=match(fight,a).priority;
            if (score>best) { best=score; choice=a.id; }
        }
        return choice;
    }

    void started(Battle &fight,const Actor &a,bool basic=true) {
        fight.started(a,basic);
        if (!size) return;
        auto *s=state(a.id);
        auto *c=fight.clock(a.id);
        if (!s || !c) return;
        auto rule=match(fight,a);
        // This callback runs only for an accepted order. Queued or
        // cancelled inputs cannot skip ahead in a pack's sequence.
        ++s->count;
        if (rule.next>=0) s->stage=rule.next;
        if (rule.recovery) {
            c->readyAt=fight.tick+rule.recovery;
            if (a.id==fight.control) c->manualAt=c->readyAt;
        }
    }
};

// The order conductor calls this on the simulation thread, once per wave.
inline Tactics &tactics() { static Tactics value; return value; }
} // namespace bunker::battle
