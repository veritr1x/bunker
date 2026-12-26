#pragma once
#include "mod_quickbar.h"
#include "../real_time/real_time_art.h"
#include <string>

namespace bunker::battle {
// The battle canvas owns these children. A screen rebuild destroys them
// together with the rest of the native HUD.
template<class Piece>
struct QuickView {
    struct Tile {
        Piece body,label,meter;
        std::string caption;
    };
    std::array<Tile,4> tiles;
    QuickView():tiles{} {}
    bool pointer=false;
    template<class UI>
    void render(UI &ui,const QuickBar &bar,bool touch) {
        auto &v=ui.v;
        for (int i=0;i<4;++i) {
            auto &s=bar.slots[i];
            auto &t=tiles[i];
            if (!s.label[0]) {
                if (t.body.obj) ui.show(t.body,false);
                continue;
            }
            if (!t.body.obj) {
                if (!touch && !pointer) {
                    ui.component(v.root,ui.u.klass("UnityEngine.UI","GraphicRaycaster"));
                    pointer=true;
                }
                t.body=ui.motif(v.rect,bar.x(i),ui.halfY-92,168,50,Inlay::Strip);
                if (!t.body.graphic) return;
                ui.u.set(ui.raycast,t.body.graphic,true);
                if (!touch) {
                    static const char *const keys[]={"5","6","7","8"};
                    ui.motif(t.body.rect,-53,0,28,28,Inlay::Button);
                    ui.piece(t.body.rect,-53,0,30,26,{.93f,.87f,.74f,1},keys[i],14);
                }
                t.label=ui.piece(t.body.rect,touch?0:16,1,touch?140:106,36,{.96f,.93f,.84f,1},"",15);
                t.meter=ui.piece(t.body.rect,0,-17,116,2,{.91f,.79f,.56f,1});
            }
            ui.show(t.body,true);
            ui.move(t.body,bar.x(i),ui.halfY-92);
            if (t.caption!=s.label) {
                t.caption=s.label;
                int units=0;
                for (unsigned char ch:t.caption) units+=ch<128?1:ch>=192?2:0;
                float pt=std::clamp((touch?210.f:164.f)/std::max(1,units),9.f,16.f)*ui.scale;
                if (v.gameFont) ui.u.set(ui.tmpSize,t.label.graphic,pt);
                else ui.u.set(ui.fontSize,t.label.graphic,int(std::round(pt)));
                t.label.caption=nullptr;
                ui.write(t.label,t.caption.c_str());
            }
            float filled=116.f*(1.f-float(s.remaining)/std::max(1,int(s.cooldown)));
            ui.resize(t.meter,filled,2);
            ui.move(t.meter,(filled-116)*.5f,-17);
            if (s.remaining) ui.paint(t.label,{.66f,.63f,.56f,1});
            else ui.paint(t.label,{.96f,.93f,.84f,1});
        }
    }
};
} // namespace bunker::battle
