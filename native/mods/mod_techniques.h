#pragma once
#include "../real_time/real_time_battle.h"
#include "mod_session.h"

namespace bunker::battle {
// A technique is a short sequence of ordinary inputs. The native battle
// still checks each input's readiness, legal targets and move restrictions.
struct Techniques {
    struct Step { int at=0,command=0; };
    struct Move {
        QuickBar::Slot state;
        std::array<Step,16> steps{};
        int count=0,ready=0;
        bool specific=false;
    };
    std::array<Move,4> moves{};
    bool enabled=false;
    int index=-1,next=0,start=0;
    static int hex(char c) {
        return c>='0' && c<='9'?c-'0':c>='a' && c<='f'?10+c-'a':-1;
    }
    void load(const std::filesystem::path &dir) {
        *this={};
        if (dir.empty()) return;
        std::istringstream stream(reincomp::local::read(dir/"external-techniques.conf",300*1024));
        int total=0,quest=-1;
        std::string header;
        if (!(stream>>header>>total) || header!="RTM1" || total<1 || total>1024) return;
        std::array<Move,4> selected{};
        bool any=false;
        for (int i=0;i<total;++i) {
            Move item;
            int id,slot,cooldown;
            std::string label;
            if (!(stream>>id>>slot>>cooldown>>label>>item.count) || id<0 ||
                slot<1 || slot>4 || cooldown<10 || cooldown>1800 || item.count<1 || item.count>16 ||
                label.empty() || label.size()>96 || label.size()%2) return;
            item.state.cooldown=uint16_t(cooldown);
            for (size_t j=0;j<label.size();j+=2) {
                int high=hex(label[j]),low=hex(label[j+1]);
                if (high<0 || low<0) return;
                int c=high*16+low;
                if (c<32 || c==127 || c=='<' || c=='>') return;
                item.state.label[j/2]=char(c);
            }
            int previous=-1;
            for (int j=0;j<item.count;++j) {
                auto &s=item.steps[j];
                if (!(stream>>s.at>>s.command) || (!j && s.at!=0) || s.at<=previous || s.at>600 ||
                    s.at>=cooldown || s.command<0 || s.command>4) return;
                previous=s.at;
            }
            if (id && quest<0) quest=reincomp::local::activeQuest(dir);
            if (id && id!=quest) continue;
            auto &dest=selected[slot-1];
            item.specific=id!=0;
            if (dest.count && dest.specific==item.specific) return;
            if (item.specific || !dest.count) dest=item;
            any=true;
        }
        if (!(stream>>std::ws).eof()) return;
        enabled=any;
        moves=selected;
    }

    // A new manual input cancels an outstanding sequence. Losing focus
    // cancels it as well. Do not replay missed steps in a burst on resume.
    void apply(Input &keys,int tick) {
        if (!enabled) return;
        if (keys.cancel || keys.attack || keys.dodge || keys.cycle || keys.change || keys.held) {
            index=-1;
            return;
        }
        for (int i=0;i<4;++i) if (keys.techniques&QuickBar::key(i)) {
            auto &m=moves[i];
            if (!m.count || tick<m.ready) continue;
            index=i;
            start=tick;
            next=0;
            m.ready=tick+m.state.cooldown;
            break;
        }
        if (index<0) return;
        auto &m=moves[index];
        if (m.steps[next].at>tick-start) return;
        while (next+1<m.count && m.steps[next+1].at<=tick-start) ++next;
        switch (m.steps[next].command) {
            case 0: keys.attack=true; break;
            case 1: keys.dodge=true; break;
            case 2: keys.change=1; break;
            case 3: keys.change=-1; break;
            case 4: keys.cycle=true; break;
        }
        if (++next==m.count) index=-1;
    }
    void populate(Display &display,int tick) const {
        // The game reserves lethal damage before the finishing animation.
        // Keep the controls in place, dimmed, until the whole HUD closes.
        if (!enabled) return;
        for (int i=0;i<4;++i) {
            auto &slot=display.bar.slots[i];
            slot=moves[i].state;
            slot.remaining=display.cleared?slot.cooldown:uint16_t(std::clamp(moves[i].ready-tick,0,int(slot.cooldown)));
        }
    }
};
} // namespace bunker::battle
