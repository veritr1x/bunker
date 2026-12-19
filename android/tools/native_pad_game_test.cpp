// Compiles the native controller's game side as the Linux player and the phones do (pad-native-game.h),
// with a resolver that finds no game: every entry must answer "nothing here" without touching memory.
// g++ -std=c++17 pad-native-game.cpp && ./a.out   (Linux or another POSIX system)
#include "pad-native-game.h"
#include <cassert>
#include <cstdio>
#include <cstring>
static int lookups=0;
static void *nothing(const char *){ ++lookups; return nullptr; }
int main(){
    pad_native_game::start(nothing);
    const auto &game=pad_native_game::game();
    float from[2]={.5f,.5f},out[2]{};
    assert(game.focus(2,1,0,from,out)==0 && lookups>0);
    assert(!game.moving());
    assert(game.move(1,0,0)==0);
    pad_native_game::configure("gamepad=on\nnative_movement=on\n");
    assert(game.moving());
    assert(game.move(1,0,0)==0);  // no movement controller in a game that is not there
    pad_native_game::configure("native_movement=off");
    assert(!game.moving());
    // The whole file is read: the setting after a long pointer line still counts.
    const char *path="pad-native-game.conf";
    if(FILE *f=std::fopen(path,"wb")){
        std::string line(70000,'x');
        std::fprintf(f,"pointer_image=%s\nnative_movement=on\n",line.c_str());
        std::fclose(f);
    }
    pad_native_game::configureFrom(path);
    assert(game.moving());
    std::remove(path);
    pad_native_game::configureFrom(path);
    assert(!game.moving());
    std::puts("Native pad game side passed: compiles portably, no game, settings.");
}
