#pragma once
// What the controller's D-pad, A, B and movement stick do natively, the same on every player: on menu screens
// the D-pad moves a focus between the game's own controls and A and B press through their own handlers
// (desktop-focus.h); on the field and in a real-time battle the movement stick goes to the game's own pan
// listener (desktop-move.h) when native movement is on, with no touch made. See docs/gamepad-movement.md.
// The Windows player (desktop-input.h) and the Linux player (play_controller.h) call this from Unity's main
// thread with the game side's functions; the phones (mobile-pad.h) call it there from the frame hook.
// Nothing here touches Unity, so the input tests drive it whole.
#include <algorithm>
#include <cstdint>

namespace pad_native {

// XInput's button bits, which every player maps its controller to.
enum : unsigned {
    Up=0x0001, Down=0x0002, Left=0x0004, Right=0x0008, Start=0x0010, Back=0x0020, L3=0x0040, R3=0x0080,
    LB=0x0100, RB=0x0200, A=0x1000, B=0x2000, X=0x4000, Y=0x8000, Arrows=Up|Down|Left|Right
};
// desktop_pad::Screen
enum Screen { Field, Battle, Menus };

// The game side. focus: DesktopPadFocus (desktop-focus.h). move: DesktopPadMove (desktop-move.h).
struct Game {
    int (*focus)(int direction,int confirm,int field,const float *from,float *out)=nullptr;
    int (*move)(float x,float y,int walk)=nullptr;
    // Native movement is on (desktop-move.h): the stick is held for the frames a pad connects.
    bool (*moving)()=nullptr;
};

struct Input {
    uint64_t ms=0;           // a steady clock
    bool connected=false;    // a controller is in use and the game takes it this frame
    bool covered=false;      // something lies over the game (the Bunker pane): nothing here acts
    bool flying=false;       // the free camera has the controller
    int screen=Field;        // what Bunker's core shows (desktop_pad::Screen)
    bool playing=false;      // a real-time battle is being played
    bool aiming=false;       // the right stick (or the touchpad) moves the ring
    bool pointer=false;      // the mouse or a real touch was used: A goes back to the ring
    bool otherFinger=false;  // a movement finger from the keyboard or a real touch is down
    bool walk=false;         // movement is at walking pace
    unsigned buttons=0;      // XInput bits
    float x=0, y=0;          // the movement stick past its dead zone, -1..1, right and up positive
    float ringX=.5f, ringY=.5f;  // where the ring stands, shares of the screen from the bottom left (Unity's)
};

struct Output {
    unsigned taken=0;        // buttons the game side handled: the player does nothing more with them
    bool stickTaken=false;   // the game side moved with the stick: no movement finger of it
    bool battleStick=false;  // ...and it went to the battle's pan listener
    bool park=false;         // the ring marks the focused control at parkX, parkY (shares from the bottom left)
    float parkX=0, parkY=0;
};

class Router {
    bool focusMode=false, onControl=false, lastA=false, lastB=false, bTaken=false;
    bool asking=false;  // the A that is down began here, and ends here
    unsigned heldArrow=0;
    uint64_t repeatAt=0;
    int padFrames=0, fingerQuiet=0;
    static int placeOf(const Input &in) { return in.screen==Battle || in.playing ? 2 : in.screen==Field ? 1 : 0; }
public:
    void reset() { *this={}; }
    // A control has the focus: A is that control's, whatever else A would do on this screen (a dialog's OK).
    bool focused() const { return onControl; }
    Output frame(const Game &game,const Input &in) {
        Output out;
        unsigned buttons=in.buttons;
        focus(game,in,buttons,out);
        move(game,in,buttons,out);
        out.taken=in.buttons&~buttons;
        return out;
    }
    // The two halves, for a player that reads the stick later in its frame (Windows). buttons: what is
    // left of the controller's; each takes what the game side handled.
    // On menu screens, and on the field while the walk is paused (a menu or question open; the game side
    // answers only then), the D-pad moves the focus and A presses the focused control. The right stick,
    // the mouse or a touch give A back to the ring, which taps where it is.
    void focus(const Game &game,const Input &in,unsigned &buttons,Output &out) {
        const bool menus=game.focus && in.connected && !in.covered && !in.flying &&
                         (in.screen==Menus || in.screen==Battle || (in.screen==Field && !in.playing));
        if (!menus || in.aiming || in.pointer) focusMode=false;
        // Then A is for what is under the ring again, not for the control that had the focus: the game side
        // forgets it (confirm 4), though not in the middle of a press.
        if (onControl && !focusMode && !(buttons&A) && !lastA && game.focus) {
            const float from[2]={in.ringX,in.ringY};
            float at[2]{};
            game.focus(0,4,placeOf(in),from,at);
            onControl=false;
        }
        int direction=0;
        unsigned arrow=0;
        if (menus) {
            static constexpr struct { unsigned button; int direction; } arrows[]={{Up,1},{Down,2},{Left,3},{Right,4}};
            for (auto [button,way]:arrows) {
                if (!(buttons&button)) continue;
                arrow=button;
                if (arrow!=heldArrow || in.ms>=repeatAt) { direction=way; repeatAt=in.ms+(arrow!=heldArrow?360:110); }
                break;
            }
            if (direction || in.screen==Field) focusMode=true;
        }
        heldArrow=arrow;
        // A also goes there before any D-pad press: a tap-anywhere screen (the title) takes it natively.
        // B too: on a page it presses the header's back arrow natively (result 4), held back from the
        // player's own Back until it is let go.
        const bool aNow=(buttons&A)!=0, bNow=(buttons&B)!=0, bEdge=bNow && !lastB;
        lastB=bNow;
        if (!bNow) bTaken=false;
        if (aNow && !lastA) asking=menus && !in.aiming;
        const bool askA=menus && ((asking && (aNow || lastA)) || (bEdge && !in.aiming));
        lastA=aNow;
        if (menus && (focusMode || askA)) {
            const float from[2]={in.ringX,in.ringY};
            float at[2]{};
            const int result=game.focus(direction,(aNow?1:0)|(bEdge?2:0),placeOf(in),from,at);
            onControl=(result&1)!=0;
            if (result&4) bTaken=true;
            if (result&1) { out.park=true; out.parkX=at[0]; out.parkY=at[1]; }
            if (result&3) buttons&=~A;
            if (!result && in.screen!=Field) focusMode=false;
            if (result || in.screen==Menus) buttons&=~Arrows;
        }
        if (bTaken) buttons&=~B;
    }
    // With native movement on, the stick (and on the field the D-pad) goes to the field's movement
    // controller or the real-time battle's pan listener; what they take is no movement finger.
    void move(const Game &game,const Input &in,unsigned &buttons,Output &out) {
        if (!game.move) return;
        // The screen is read from the game only while a pad is connected, so it is stale on the frames a
        // pad connects: hold the stick until it is current, or one brief movement finger slips out where
        // the battle should have taken the stick. Without native movement the stick is always the
        // movement finger, and holding it would only delay it.
        padFrames=in.connected?std::min(padFrames+1,3):0;
        const bool settling=padFrames<3 && game.moving && game.moving();
        const bool usable=in.connected && !in.covered && !in.flying;
        const bool field=usable && !in.playing && in.screen==Field;
        const bool battle=usable && (in.playing || in.screen==Battle);
        float x=field || battle ? in.x : 0, y=field || battle ? in.y : 0;
        if (settling) x=y=0;
        if (field && !x && !y) {
            x=(buttons&Right?1.f:0.f)-(buttons&Left?1.f:0.f);
            y=(buttons&Up?1.f:0.f)-(buttons&Down?1.f:0.f);
            if (x && y) { x*=.7071f; y*=.7071f; }
        }
        // A movement finger (keyboard, or a real touch) shares the stick's pan listener: one finger's end
        // would also end the stick's pan. The stick yields while one is down and for a few frames after.
        fingerQuiet=in.otherFinger ? 3 : fingerQuiet>0 ? fingerQuiet-1 : 0;
        if (fingerQuiet) x=y=0;
        const int taken=game.move(x,y,int(in.walk)|(battle?2:0));
        out.battleStick=taken && battle;
        if (taken && field) { out.stickTaken=true; buttons&=~Arrows; }
        if (settling) out.stickTaken=true;
    }
};

}  // namespace pad_native
