// The phones' native controller bridge (mobile-pad.h), compiled as real_time.cpp compiles it, against a
// stand-in for Bunker's core and a resolver that finds no game: the two threads' hand-over and what is owned.
#include "input/mobile-pad.h"
#include <cassert>
#include <cstdio>
static PadState shownState{};
extern "C" void bunker_pad_state(PadState *out) { *out=shownState; }
int real_time_active(void) { return 0; }
static void *nothing(const char *) { return nullptr; }
int main() {
    using namespace reincomp::mobile_pad;
    float park[3]{};
    // Nothing is owned before the game's thread has run, or with no game.
    assert(input(pad_native::A,0,0,.5f,.5f,Connected,park)==0);
    shownState.screen=PAD_SCREEN_MENUS;
    frame(nothing,1000);
    // Menus: the D-pad is the game side's (the focus), even with no control found yet.
    assert(input(0,0,0,.5f,.5f,Connected,park)==pad_native::Arrows);
    // A press that comes and goes between two frames still reaches the game's thread.
    input(pad_native::Down,0,0,.5f,.5f,Connected,park);
    input(0,0,0,.5f,.5f,Connected,park);
    assert(shared().pressed.load()==pad_native::Down);
    frame(nothing,1016);
    assert(shared().pressed.load()==0);
    // Covered or no controller: nothing owned.
    input(0,0,0,.5f,.5f,Connected|Covered,park); frame(nothing,1032);
    assert(input(0,0,0,.5f,.5f,Connected,park)==0);
    // No actor in this fake game: touch keeps the stick even with native movement on.
    shownState.screen=PAD_SCREEN_FIELD; frame(nothing,1048);
    assert(pad_native_game::game().moving());
    assert(input(0,1,0,.5f,.5f,Connected,park)==0);
    frame(nothing,1064);
    assert(input(0,0,0,.5f,.5f,Connected,park)==0);
    frame(nothing,1080);
    assert(input(0,0,0,.5f,.5f,Connected,park)==0);
    pad_native_game::configure("native_movement=off");
    frame(nothing,1096);
    assert(input(0,1,0,.5f,.5f,Connected,park)==0);
    pad_native_game::configure("");
    shownState.screen=PAD_SCREEN_BATTLE; frame(nothing,1112);
    assert(!(input(0,1,0,.5f,.5f,Connected,park)&Stick));
    // The settings file is read on the game's thread.
    reincomp_pad_settings("/nonexistent/controller.conf");
    frame(nothing,3000);
    std::puts("Mobile pad bridge passed: hand-over, short presses, owned buttons, settings.");
}
