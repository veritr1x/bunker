#pragma once
// Portable field ABI v1. Only fixed-size little-endian values cross the player
// boundary. Names address entries in this mod's archive, never host paths.
#include "../reincomp_scene.h"
#include "math3.h"
#include <cstdint>
#include <cstring>
#include <type_traits>

namespace reincomp::field {
constexpr uint32_t abi=0x31444652, maxJoints=256, maxModels=12, maxPlayers=6;
constexpr uint32_t bankLimit=12*1024*1024, saveLimit=4096;

template<unsigned N> struct String {
    char bytes[N]{};
    void set(const char *text) {
        auto n=std::strlen(text);
        if(n>=N)__builtin_trap();
        std::memcpy(bytes,text,n+1);
    }
    bool is(const char *text) const {return !std::strncmp(bytes,text,N);}
};
using Name=String<64>;
struct Joint {V offset;Q rotation;};
struct Model {Name name;uint32_t offset=0,bytes=0;};
struct Target {
    uint32_t found=0,visible=0;
    Joint joints[24]; // current world-space body transforms, with root last
};
struct Input {
    uint32_t version=abi,scene=0,first=0,battle=0,touch=0;
    float scaledTime=0;
    ReincompSceneInput controls{};
    int32_t options[32]{};
    uint32_t modelCount=0;
    Model models[maxModels];
    Target actors[maxPlayers];
    uint32_t saveLength=0;
    uint8_t save[saveLimit]{};
};

struct Part {
    Name name;
    uint32_t shown=1;
    Joint transform;
    void show(bool on) {shown=on;}
    void offset(V p,Q q={}) {transform={p,q};}
};
struct Actor {
    Name model,shadow,scan;
    uint32_t count=0,shown=1;
    Joint root,contact;
    Color tint,signal;
    V2 scroll;
    Joint joints[maxJoints];
};
struct Widget {
    Name image;
    String<256> text;
    int32_t parent=-1;
    uint32_t shown=1,alignment=0x202;
    float x=0,y=0,width=0,height=0,fontSize=0,opacity=1;
    Color color;
};
enum Mixer : uint32_t { Effects, Music, Ambience };
struct Cue {
    Name clip;
    uint32_t mixer=Effects;
    float gain=0,pan=0;
};
struct Output {
    uint32_t version=abi;
    enum { Stay, Advance, Retire };
    uint32_t transition=Stay,paused=0;
    Name world;
    float emphasis=1;
    Shot camera;
    uint32_t partCount=0,actorCount=0,widgetCount=0,cueCount=0;
    Part parts[96];
    Actor actors[8];
    float scale=1;
    Widget widgets[48];
    Cue loop;
    Cue cues[12];
    enum { NoChange, Write, Clear };
    uint32_t checkpoint=NoChange,saveLength=0;
    uint8_t save[saveLimit]{};
};
static_assert(sizeof(ReincompSceneInput)==32 && sizeof(Joint)==28);
static_assert(std::is_trivially_copyable_v<Input> && std::is_trivially_copyable_v<Output>);
} // namespace reincomp::field
