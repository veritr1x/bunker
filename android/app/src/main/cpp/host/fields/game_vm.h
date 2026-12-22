#pragma once
#include "index.h"
#include "../../sdk/field/game.h"
#include <algorithm>
#include <cmath>
#include <string_view>

#ifdef REINCOMP_GAME_V1
#error "The host reads both layouts. Define REINCOMP_GAME_V1 only for a guest."
#endif

namespace reincomp::game {
using field::verify;

// Overlay images are PNG files, as for field art. The limits keep one pack's
// decoded RGBA textures near 4 MiB on a phone.
constexpr unsigned maxImages=16;
constexpr size_t maxImageBytes=256*1024, maxImageTotal=1024*1024;
constexpr uint32_t maxImageSide=512, maxImagePixels=1024*1024;

// A pack may ship clips in one UnityFS bundle per player. The importer puts
// this player's bundle in the package, so the host never opens a path.
constexpr size_t maxClipBundle=16*1024*1024;

struct Clip { std::string name, state; bool pack=false; };
struct Part { std::string source, target; unsigned mode; };
struct Package {
    uint32_t abi=version;
    std::string actor;
    std::vector<Clip> clips;
    std::vector<std::vector<Part>> costumes;
    std::vector<field::Bytes> images;
    field::Bytes clipBundle;
    field::Bytes wasm;

    static Package decode(const field::Bytes &bytes) {
        field::Block b{bytes.data(),bytes.size()};
        // RGH1 packages keep the original frame layout and have no images.
        Package p;
        p.abi=b.get<uint32_t>();
        verify(p.abi==v1::version || p.abi==v2::version,"Unsupported game hook version");
        auto name=[&](bool optional=false) {
            auto s=b.take(64);
            const char *text=reinterpret_cast<const char *>(s.p);
            verify(!text[63] && (optional || *text));
            std::string value(text);
            verify(value.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_ .()-")==std::string::npos);
            return value;
        };
        p.actor=name(true);
        auto animations=b.number(64),outfits=b.number(8);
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
        if(p.abi==v2::version) {
            auto count=b.number(maxImages);
            size_t total=0,pixels=0;
            for(unsigned i=0;i<count;i++) {
                auto image=b.take(b.number(maxImageBytes,33));
                verify(!std::memcmp(image.p,"\211PNG\r\n\032\n\0\0\0\rIHDR",16),"Invalid game overlay image");
                auto side=[&](size_t at) {
                    auto q=image.p+at;
                    return (uint32_t(q[0])<<24)|(uint32_t(q[1])<<16)|(uint32_t(q[2])<<8)|q[3];
                };
                auto w=side(16),h=side(20);
                total+=image.n;pixels+=size_t(w)*h;
                verify(w && h && w<=maxImageSide && h<=maxImageSide && total<=maxImageTotal &&
                       pixels<=maxImagePixels,"Invalid game overlay image");
                p.images.emplace_back(image.p,image.p+image.n);
            }
        }
        // Optional, before the module: one flag per clip (1 loads it from the
        // pack's bundle), then this player's bundle, empty if the pack has none.
        if(b.n>=4 && !std::memcmp(b.p,"RGHB",4)) {
            b.take(4);
            auto flags=b.take(p.clips.size());
            bool any=false;
            for(size_t i=0;i<flags.n;i++) {
                verify(flags.p[i]<=1,"Invalid game clip bundle");
                p.clips[i].pack=flags.p[i];
                any|=p.clips[i].pack;
            }
            auto data=b.take(b.number(maxClipBundle));
            verify(any && (!data.n || (data.n>=8 && !std::memcmp(data.p,"UnityFS\0",8))),"Invalid game clip bundle");
            p.clipBundle.assign(data.p,data.p+data.n);
        }
        verify(b.n>=8 && b.n<=512*1024 && !std::memcmp(b.p,"\0asm\1\0\0\0",8),"Invalid game hook module");
        p.wasm.assign(b.p,b.p+b.n);
        return p;
    }
};

// Strict UTF-8 for overlay labels. Rejects invalid, truncated and overlong
// sequences, surrogates and values above U+10FFFF. Also rejects C0 and C1
// controls, DEL, angle brackets (TextMeshPro rich text), bidirectional
// controls and zero-width characters. The caller guarantees a terminator.
inline bool validLabel(const char *text) {
    auto at=reinterpret_cast<const unsigned char*>(text);
    while(*at) {
        uint32_t c=*at++,minimum=0;unsigned extra=0;
        if(c<0x80){}
        else if(c>=0xc2 && c<=0xdf){c&=31;minimum=0x80;extra=1;}
        else if(c>=0xe0 && c<=0xef){c&=15;minimum=0x800;extra=2;}
        else if(c>=0xf0 && c<=0xf4){c&=7;minimum=0x10000;extra=3;}
        else return false;
        while(extra--) {
            if((*at&0xc0)!=0x80)return false;
            c=(c<<6)|(*at++&63);
        }
        if(c<minimum || c>0x10ffff || (c>=0xd800 && c<=0xdfff))return false;
        if(c<32 || (c>=0x7f && c<=0x9f) || c=='<' || c=='>')return false;
        if((c>=0x200b && c<=0x200f) || (c>=0x202a && c<=0x202e) ||
           (c>=0x2066 && c<=0x2069) || c==0xfeff)return false;
    }
    return true;
}

inline void validate(const Output &out,const Package &pack) {
    verify(out.abi==version && out.count<=maxWidgets && out.animation<=pack.clips.size() &&
           out.costume<=pack.costumes.size() && uint32_t(out.drive)<=uint32_t(Drive::Stop),
           "Invalid game hook command");
    verify(std::abs(out.x)<=1 && std::abs(out.z)<=1 && out.level<=3);
    if(out.drive==Drive::Move)verify(out.level>0 && out.x*out.x+out.z*out.z>=0.0001f);
    verify(out.speed>=0 && out.speed<=maxSpeed,"Invalid game hook speed");
    for(auto &h:out.hud)verify(uint32_t(h.placement)<=uint32_t(Placement::Offset) &&
                               std::abs(h.x)<=1 && std::abs(h.y)<=1,"Invalid game HUD layout");
    for(unsigned i=0;i<out.count;i++)verify(out.widgets[i].image<=pack.images.size(),"Invalid game overlay image");
    for(unsigned i=0;i<out.count;i++) {
        auto &w=out.widgets[i];
        verify(w.width>=24 && w.height>=24 && w.height<=180 && w.width<=880 &&
               std::abs(w.x)+w.width/2<=640 && std::abs(w.y)+w.height/2<=360 &&
               w.button<=1023 && !(w.button & (w.button-1)), "Invalid game overlay bounds");
        // TextMeshPro parses rich text by default. Never forward tags, embedded
        // links or unterminated guest strings to the player's UI.
        verify(std::memchr(w.label,0,sizeof w.label)!=nullptr);
        verify(validLabel(w.label),"Invalid game overlay label");
    }
}

// An RGH1 guest writes the original layout: no speed, images or swap, and
// the game's HUD left as it is.
inline Output upgrade(const v1::Output &old) {
    Output out;
    out.abi=old.abi==v1::version?version:0;
    out.drive=old.drive;out.x=old.x;out.z=old.z;out.level=old.level;
    out.animation=old.animation;out.costume=old.costume;out.count=old.count;
    for(unsigned i=0;i<maxWidgets;i++) {
        auto &from=old.widgets[i];auto &to=out.widgets[i];
        to.x=from.x;to.y=from.y;to.width=from.width;to.height=from.height;
        to.color=from.color;to.button=from.button;
        std::memcpy(to.label,from.label,sizeof to.label);
    }
    return out;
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
        // The package tag selects the frame layout. Old guests see only the
        // capabilities and unavailable bits that existed for them.
        input.abi=pack.abi;
        Output out;
        bool ran;
        if(pack.abi==v1::version) {
            constexpr uint32_t known=Movement|Animation|Costume|Overlay|MeshSwap;
            input.capabilities&=known;input.unavailable&=known;
            v1::Output old;
            ran=field::rein_field_frame(vm.get(),&input,v1::inputSize,&old,sizeof old);
            if(ran)out=upgrade(old);
        } else ran=field::rein_field_frame(vm.get(),&input,sizeof input,&out,sizeof out);
        verify(ran,"Game hook trapped or exceeded its frame budget");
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
