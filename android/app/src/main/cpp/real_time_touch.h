#pragma once

#include "real_time_controls.h"
#include <algorithm>
#include <cmath>

namespace bunker::battle {

// Coordinates use the same virtual pixels as the battle canvas. Touches in
// the game's native stick, portrait or skill areas remain native touches.
struct TouchLayout {
    using Key=Controls::Button;
    struct Button {
        Key key;
        float right,bottom;
        int extent;
        const char *caption;
    };
    static constexpr Button buttons[] = {
        {Controls::Attack,110,226,154,"ATTACK"},
        {Controls::Dodge,257,236,132,"DODGE"},
        {Controls::Target,85,363,114,"TARGET"},
        {Controls::Next,211,355,114,"SWITCH"}
    };
    static constexpr size_t size=sizeof(buttons)/sizeof(buttons[0]);
    float width=0, height=0, scale=1, inset=0;
    bool party=false;

    void fit(int w,int h,bool canSwitch,float rightInset=0) {
        if (w<=0 || h<=0) { *this={}; return; }
        scale=std::min(h/720.f,w/960.f);
        width=w/scale;
        height=h/scale;
        inset=std::clamp(rightInset/scale,0.f,width*.12f);
        party=canSwitch;
    }
    const Button *hit(float x,float y) const {
        if (!width || !height) return nullptr;
        float right=width-x/scale-inset, bottom=y/scale;
        for (const auto &b:buttons) {
            if (!party && b.key==Controls::Next) continue;
            // A generous rectangular hit region behind the diamond. The
            // centre of the adjacent key is always out of range.
            float dx=std::abs(right-b.right),dy=std::abs(bottom-b.bottom);
            if (std::max(dx,dy)<b.extent*.445f && dx+dy<b.extent*.64f) return &b;
        }
        return nullptr;
    }
};

struct TouchKeys {
    struct Finger { int id=-1; unsigned key=0; bool seen=false; };
    std::array<Finger,10> fingers{};
    unsigned pressed=0;
    void begin() {
        pressed=0;
        for (auto &f:fingers) f.seen=false;
    }
    // Bind on touch-down. Steering through an action does not press it.
    // Sliding off a button cancels it without firing its neighbour.
    void contact(const TouchLayout &ui,int id,float x,float y,int phase) {
        if (id<0 || phase<0 || phase>=3) return;
        const auto *b=ui.hit(x,y);
        if (!b) return;
        if (phase==0) {
            for (auto &f:fingers) if (f.id==id) f={};
            for (auto &f:fingers) if (f.id<0) {
                f={id,unsigned(b->key),true};
                pressed|=f.key;
                return;
            }
        }
        for (auto &f:fingers) if (f.id==id && f.key==b->key) f.seen=true;
    }
    unsigned finish() {
        unsigned down=0;
        for (auto &f:fingers) {
            if (!f.seen) f={};
            else down|=f.key;
        }
        return down;
    }
};
} // namespace bunker::battle
