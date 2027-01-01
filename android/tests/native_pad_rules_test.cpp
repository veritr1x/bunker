// The native controller rules every player shares (pad-native.h), with a fake game side.
// g++ -std=c++17 pad-native.cpp && ./a.out
#include "input/pad-native.h"
#include <cassert>
#include <cstdio>
#include <vector>

using namespace pad_native;
struct Call { int direction, confirm, field; float from[2]; };
static std::vector<Call> calls;
static int answer=0;
static float placeAt[2]={.25f,.75f};
static int focusCall(int direction,int confirm,int field,const float *from,float *out){
    calls.push_back({direction,confirm,field,{from[0],from[1]}});
    out[0]=placeAt[0];out[1]=placeAt[1];
    return answer;
}
struct Move { float x, y; int walk; };
static std::vector<Move> moves;
static int moveAnswer=1;
static bool nativeOn=true;
static int moveCall(float x,float y,int walk){moves.push_back({x,y,walk});return moveAnswer;}

int main(){
    Game game;
    game.focus=focusCall;game.move=moveCall;game.moving=[]{return nativeOn;};
    Router r;
    Input in;
    in.connected=true;in.screen=Menus;in.ms=1000;
    auto step=[&](unsigned buttons,uint64_t later=16){in.ms+=later;in.buttons=buttons;return r.frame(game,in);};

    // Menus: nothing asked until a D-pad press or A.
    calls.clear();step(0);assert(calls.empty());
    // A press of the D-pad moves the focus once, then repeats after 360 ms and every 110 ms.
    answer=1;
    auto out=step(Down);
    assert(calls.size()==1 && calls[0].direction==2 && calls[0].field==0);
    assert(out.park && out.parkX==.25f && out.parkY==.75f && (out.taken&Down));
    step(Down,200);assert(calls.back().direction==0);
    step(Down,200);assert(calls.back().direction==2);
    step(Down,60);assert(calls.back().direction==0);
    step(Down,60);assert(calls.back().direction==2);
    step(Right);assert(calls.back().direction==4);  // another arrow is a new press
    // A on a focused control is the game side's (result 2), not a tap of the ring.
    answer=2;out=step(A);assert(calls.back().confirm==1 && (out.taken&A));
    // Nothing to focus on a menu screen: the D-pad is still taken (lists scroll natively); A goes back to the ring.
    answer=0;out=step(0);
    out=step(Up);assert((out.taken&Up) && !out.park);
    out=step(A);assert(!(out.taken&A));
    // B on a page: the header's back arrow (result 4) takes B until it is let go.
    answer=4;out=step(B);assert(calls.back().confirm==2 && (out.taken&B));
    answer=0;out=step(B);assert(out.taken&B);
    out=step(0);out=step(B);assert(!(out.taken&B));  // a new press the game side did not take
    // The right stick or a pointer gives the focus up: the game side forgets it, once, and A is the ring's again.
    answer=1;step(0);step(Left);assert(r.focused());step(0);calls.clear();
    in.aiming=true;out=step(0);assert(calls.size()==1 && calls[0].confirm==4 && !calls[0].direction && !out.park && !r.focused());
    calls.clear();out=step(A);assert(calls.empty() && !(out.taken&A));
    in.aiming=false;step(0);
    answer=1;step(Left,400);step(0);assert(r.focused());
    calls.clear();in.pointer=true;step(0);in.pointer=false;assert(calls.size()==1 && calls[0].confirm==4);
    calls.clear();step(0);assert(calls.empty() && !r.focused());
    // Not in the middle of a press: the control that took A down also takes it up.
    step(Left,400);step(A);calls.clear();
    in.aiming=true;out=step(A);assert(calls.size()==1 && calls[0].confirm==1 && (out.taken&A) && r.focused());
    step(0);assert(calls.size()==2 && calls[1].confirm==0);
    step(0);assert(calls.size()==3 && calls[2].confirm==4 && !r.focused());
    // A press that began under the ring stays there when the stick comes to rest.
    step(A);in.aiming=false;out=step(A);assert(calls.size()==3 && !(out.taken&A));step(0);assert(calls.size()==3);
    // A still down from before this screen is not a press on it.
    in.covered=true;step(A);in.covered=false;step(A);assert(calls.size()==3);step(0);
    // A control keeps the focus, and A, however long nothing is pressed.
    step(Left,400);for(int i=0;i<200;++i)step(0);
    assert(r.focused());out=step(A);assert((out.taken&A) && calls.back().confirm==1);step(0);
    // Covered (the Bunker pane), flying, or no controller: the focus is let go, then nothing.
    in.covered=true;calls.clear();step(Up,400);assert(calls.size()==1 && calls[0].confirm==4);
    calls.clear();step(0);step(Up,400);assert(calls.empty());in.covered=false;
    in.connected=false;step(Up,400);assert(calls.empty());in.connected=true;

    // The field: asked every frame (the game side answers only while the walk is paused).
    in.screen=Field;calls.clear();answer=0;moves.clear();step(0);
    assert(calls.size()==1 && calls[0].field==1);
    // A real-time battle being played is not a menu: no focus there.
    in.playing=true;calls.clear();step(Up,400);assert(calls.empty());in.playing=false;
    // A battle's menu: field 2.
    in.screen=Battle;calls.clear();answer=1;step(Up,400);assert(calls.size()==1 && calls[0].field==2);

    // Movement. The stick is held for the frames a pad connects, while native movement is on.
    Router m;answer=0;  // the field walks: the game side answers no focus
    in={};in.screen=Field;in.x=1;in.ms=5000;
    moves.clear();
    in.connected=true;
    for(int i=0;i<2;++i){auto o=m.frame(game,in);assert(o.stickTaken && moves.back().x==0);}
    out=m.frame(game,in);assert(out.stickTaken && moves.back().x==1 && moves.back().walk==0);
    // Without native movement there is no hold.
    Router plain;nativeOn=false;moves.clear();
    out=plain.frame(game,in);assert(moves.back().x==1);nativeOn=true;
    // The D-pad walks on the field when the stick rests, diagonals at full length.
    in.x=0;in.buttons=Up|Right;in.walk=true;
    out=m.frame(game,in);
    assert(moves.back().x>.7f && moves.back().y>.7f && moves.back().walk==1 && (out.taken&Up) && (out.taken&Right));
    in.buttons=0;in.walk=false;
    // A movement finger from the keyboard or a touch: the stick yields, and for two frames after.
    in.x=1;in.otherFinger=true;m.frame(game,in);assert(moves.back().x==0);
    in.otherFinger=false;
    for(int i=0;i<2;++i){m.frame(game,in);assert(moves.back().x==0);}
    m.frame(game,in);assert(moves.back().x==1);
    // A real-time battle: the battle's pan listener (walk +2); the stick still steers the battle.
    in.playing=true;out=m.frame(game,in);
    assert(moves.back().walk==2 && out.battleStick && !out.stickTaken);
    in.playing=false;
    // Menus: no movement.
    in.screen=Menus;m.frame(game,in);assert(moves.back().x==0 && moves.back().y==0);
    // The game side did not take the stick (no controller found): the player keeps it.
    in.screen=Field;moveAnswer=0;out=m.frame(game,in);assert(!out.stickTaken);
    std::puts("Native pad passed: focus, repeat, A, B, release, field, battle, movement, hold, D-pad walk, fingers.");
}
