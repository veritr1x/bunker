#pragma once
#include "index.h"
#include "../../sdk/field/game.h"
#include <algorithm>
#include <cmath>
#include <string_view>

namespace reincomp::game {
using field::verify;

struct Clip { std::string name, state; };
struct Part { std::string source, target; unsigned mode; };
struct Package {
    std::string actor;
    std::vector<Clip> clips;
    std::vector<std::vector<Part>> costumes;
    field::Bytes wasm;

    static Package decode(const field::Bytes &bytes) {
        field::Block b{bytes.data(),bytes.size()};
        verify(b.get<uint32_t>()==version,"Unsupported game hook version");
        auto name=[&](bool optional=false) {
            auto s=b.take(64);
            const char *text=reinterpret_cast<const char *>(s.p);
            verify(!text[63] && (optional || *text));
            std::string value(text);
            verify(value.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_ .()-")==std::string::npos);
            return value;
        };
        Package p;
        p.actor=name(true);
        auto animations=b.number(16),outfits=b.number(8);
        verify(!p.actor.empty() || (!animations && !outfits));
        for(unsigned i=0;i<animations;i++)p.clips.push_back({name(),name(true)});
        for(unsigned i=0;i<outfits;i++) {
            auto count=b.number(8,1);
            auto &parts=p.costumes.emplace_back();
            std::set<std::string> names;
            for(unsigned j=0;j<count;j++) {
                Part part{name(),name(),b.number(2)};
                verify(names.insert(part.source).second && names.insert(part.target).second);
                parts.push_back(part);
            }
        }
        verify(b.n>=8 && b.n<=512*1024 && !std::memcmp(b.p,"\0asm\1\0\0\0",8),"Invalid game hook module");
        p.wasm.assign(b.p,b.p+b.n);
        return p;
    }
};

inline void validate(const Output &out,const Package &pack) {
    verify(out.abi==version && out.count<=maxWidgets && out.animation<=pack.clips.size() &&
           out.costume<=pack.costumes.size() && uint32_t(out.drive)<=uint32_t(Drive::Stop),
           "Invalid game hook command");
    verify(std::abs(out.x)<=1 && std::abs(out.z)<=1 && out.level<=3);
    if(out.drive==Drive::Move)verify(out.level>0 && out.x*out.x+out.z*out.z>=0.0001f);
    for(unsigned i=0;i<out.count;i++) {
        auto &w=out.widgets[i];
        verify(w.width>=24 && w.height>=24 && w.height<=180 && w.width<=880 &&
               std::abs(w.x)+w.width/2<=640 && std::abs(w.y)+w.height/2<=360 &&
               w.button<=1023 && !(w.button & (w.button-1)), "Invalid game overlay bounds");
        // TextMeshPro parses rich text by default. Never forward tags, embedded
        // links or unterminated guest strings to the player's UI.
        verify(std::memchr(w.label,0,sizeof w.label)!=nullptr);
        for(auto p=w.label;*p;++p)verify(*p>=32 && *p<=126 && *p!='<' && *p!='>');
    }
}

struct Program {
    std::unique_ptr<field::Vm,decltype(&field::rein_field_free)> vm{nullptr,field::rein_field_free};
    Output last{};
    uint32_t previous=0;
    bool first=true;
    void open(const Package &pack) {
        vm.reset(field::rein_field_create(pack.wasm.data(),pack.wasm.size(),nullptr,0));
        verify(bool(vm),"Cannot load game-v1 program");
        previous=0;first=true;last=Output{};
    }
    uint32_t hit(float x,float y) const {
        for(unsigned i=last.count;i>0;--i) {
            auto &w=last.widgets[i-1];
            if(std::abs(w.x-x)<=w.width/2 && std::abs(w.y-y)<=w.height/2)
                return (FirstWidget<<(i-1))|w.button;
        }
        return 0;
    }
    const Output &tick(Input input,const Package &pack) {
        input.first=first;
        input.pressed=input.held & ~previous;
        input.released=previous & ~input.held;
        previous=input.held;first=false;
        Output out;
        verify(field::rein_field_frame(vm.get(),&input,sizeof input,&out,sizeof out),
               "Game hook trapped or exceeded its frame budget");
        validate(out,pack);
        last=out;
        return last;
    }
};

// Input coordinates are bottom-left device pixels. A fixed safe area allows
// the same script to lay out controls on a phone and an ultrawide display.
inline float scale(int width,int height) {
    return std::max(.01f,std::min(width/1280.f,height/720.f));
}
struct Controls {
    int width=0,height=0;
    uint32_t held=0;
    float seconds=0, x=0,y=0;
    bool inactive=true, touch=false;
    float x2=0,y2=0;
    bool second=false;
    void sample(Input &in,const Program &program) const {
        float s=scale(width,height);
        in.seconds=std::isfinite(seconds)?std::clamp(seconds,0.f,.1f):0.f;
        in.pointerX=(x-width*.5f)/s;in.pointerY=(y-height*.5f)/s;
        in.held=held;
        if(touch)in.held|=Touch|program.hit(in.pointerX,in.pointerY);
        if(second)in.held|=Touch|program.hit((x2-width*.5f)/s,(y2-height*.5f)/s);
    }
};

inline void movement(const Output &out, unsigned capacity,float &x,float &z,int &level) {
    if(out.drive==Drive::Move) {
        auto magnitude=std::hypot(out.x,out.z);
        x=out.x/magnitude;z=out.z/magnitude;
        level=int(std::min(capacity,out.level));
    } else {x=z=0;level=0;}
}
} // namespace reincomp::game
