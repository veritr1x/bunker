#pragma once
// game-v2. Little-endian fixed width data, no guest pointers or callbacks.
// Export memory and field(int). Return the Input offset for field(0), 0 for
// field(1), and the updated Output offset for field(2). One VM per field actor.
// A pack declares "abi": 2 to run a guest built with this layout. Define
// REINCOMP_GAME_V1 to build a guest for a pack without it (RGH1).
#include <stdint.h>

namespace reincomp::game {
constexpr unsigned maxWidgets = 8;
// Meters per second. The game itself clamps horizontal speed at 30.
constexpr float maxSpeed = 15;
enum Button : uint32_t {
    A=1, B=2, X=4, Y=8, LB=16, RB=32, Up=64, Down=128, Left=256, Right=512,
    Touch=1024, FirstWidget=1u<<16
};
enum Capability : uint32_t {
    Movement=1, Animation=2, Costume=4, Overlay=8, MeshSwap=16, Speed=32, Image=64,
    HudLayout=128, Swap=256
};
enum class Drive : uint32_t { Stock, Move, Stop };
// The game's own field HUD elements a program may hide or move: the Mama menu
// button and the touch interact button beside it. The interaction marker over
// objects in the world is not one of them.
enum HudElement : unsigned { MamaButton, AccessButton };
constexpr unsigned hudElements = 2;
enum class Placement : uint32_t { Stock, Hide, Offset };
// Progress of the latest swap request, reported in Input.swapState.
// Unknown: no playable actor in the master data for that id.
enum class SwapState : uint32_t { Idle, Working, Done, Unknown, Failed };
// Output.swap names a costume id, or with this bit an ActorId directly, for a
// character the master data has as an actor but not as a costume.
constexpr uint32_t swapActor = 0x80000000u;

// The original layout. Players still run packs without "abi": 2 with it.
namespace v1 {
constexpr uint32_t version = 0x31484752u; // RGH1
// An RGH1 guest is given only the first 144 bytes of Input.
constexpr unsigned inputSize = 144;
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
static_assert(sizeof(Widget)==104 && sizeof(Output)==864, "game-v1 layout");
} // namespace v1

namespace v2 {
constexpr uint32_t version = 0x32484752u; // RGH2
// Coordinates are centered, positive up, in a 1280 x 720 safe area.
// A widget with a nonzero button also acts as a virtual controller button.
// A nonzero image draws that one-based entry of the pack's images over the
// background and under the label.
struct Widget {
    float x=0, y=0, width=220, height=52;
    uint32_t color=0x242620ef, button=0, image=0;
    char label[80]{};
};
// Offset moves the element by x and y fractions of the screen's width and
// height, each between -1 and 1, positive right and up. Stock leaves it to
// the game.
struct Hud {
    Placement placement=Placement::Stock;
    float x=0, y=0;
};
// A nonzero speed sets the actor's movement speed in meters per second while
// it moves. Zero returns movement to the playing clip's own speed. hud is
// indexed by HudElement.
// A swap value that is nonzero and differs from the previous frame's asks to
// play as the character of that costume id (EntityMCostume), or of swapActor
// plus an ActorId, in place, keeping position and facing. Input.swap and
// Input.swapState report the outcome.
struct Output {
    uint32_t abi=version;
    Drive drive=Drive::Stock;
    float x=0, z=0;
    uint32_t level=0, animation=0, costume=0, count=0;
    float speed=0;
    Hud hud[hudElements]{};
    uint32_t swap=0;
    Widget widgets[maxWidgets]{};
};
static_assert(sizeof(Hud)==12 && sizeof(Widget)==108 && sizeof(Output)==928, "game-v2 layout");
} // namespace v2

#ifdef REINCOMP_GAME_V1
using v1::version;
using v1::Widget;
using v1::Output;
#else
using v2::version;
using v2::Widget;
using v2::Output;
#endif

struct Input {
    uint32_t abi=version, first=0, scene=0, capabilities=0;
    uint32_t held=0, pressed=0, released=0, level=0;
    float seconds=0, x=0, y=0, z=0, directionX=0, directionZ=0;
    float pointerX=0, pointerY=0;
    uint32_t animation=0, costume=0, unavailable=0, maxLevel=0;
    char actor[64]{};
    // RGH2 only: the latest swap request, as the guest sent it, and its progress.
    // A request made while another is Working is refused and not queued.
    uint32_t swap=0;
    SwapState swapState=SwapState::Idle;
    bool chord(uint32_t mask) const {
        return (held & mask)==mask && (pressed & mask)!=0;
    }
};
static_assert(sizeof(Input)==152 && __builtin_offsetof(Input,swap)==v1::inputSize, "game input layout");
} // namespace reincomp::game
