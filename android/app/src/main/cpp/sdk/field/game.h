#pragma once
// game-v1. Little-endian fixed width data, no guest pointers or callbacks.
// Export memory and field(int). Return the Input offset for field(0), 0 for
// field(1), and the updated Output offset for field(2). One VM per field actor.
#include <stdint.h>

namespace reincomp::game {
constexpr uint32_t version = 0x31484752u; // RGH1
constexpr unsigned maxWidgets = 8;
enum Button : uint32_t {
    A=1, B=2, X=4, Y=8, LB=16, RB=32, Up=64, Down=128, Left=256, Right=512,
    Touch=1024, FirstWidget=1u<<16
};
enum Capability : uint32_t {
    Movement=1, Animation=2, Costume=4, Overlay=8, MeshSwap=16
};
enum class Drive : uint32_t { Stock, Move, Stop };

struct Input {
    uint32_t abi=version, first=0, scene=0, capabilities=0;
    uint32_t held=0, pressed=0, released=0, level=0;
    float seconds=0, x=0, y=0, z=0, directionX=0, directionZ=0;
    float pointerX=0, pointerY=0;
    uint32_t animation=0, costume=0, unavailable=0, maxLevel=0;
    char actor[64]{};
    bool chord(uint32_t mask) const {
        return (held & mask)==mask && (pressed & mask)!=0;
    }
};

// Coordinates are centered, positive up, in a 1280 x 720 safe area.
// A widget with a nonzero button also acts as a virtual controller button.
struct Widget {
    float x=0, y=0, width=220, height=52;
    uint32_t color=0x242620ef, button=0;
    char label[80]{};
};

struct Output {
    uint32_t abi=version;
    Drive drive=Drive::Stock;
    float x=0, z=0;
    uint32_t level=0, animation=0, costume=0, count=0;
    Widget widgets[maxWidgets]{};
};
static_assert(sizeof(Input)==144 && sizeof(Widget)==104 && sizeof(Output)==864, "game-v1 layout");
} // namespace reincomp::game
