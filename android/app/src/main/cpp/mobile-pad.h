#pragma once
// The native controller on the phones (docs/gamepad-movement.md). Their controller code (Android's
// PadInput.java, iOS's LunarPad.m) runs on the platform's UI thread and the game on Unity's, so the UI thread
// hands over the controller as it stands, and once a frame on Unity's thread (real_time_frame) the rules
// every player shares (pad-native.h) act on it with the game side (pad-native-game.h). That frame also
// publishes what the game side owns now, which the UI thread then leaves alone: the D-pad on menu screens
// and while a question is open on the field; A while a control has the focus; B while a page's back arrow
// shows; the movement stick (and the field's D-pad) with native movement on. Native movement is the
// field's only: in a real-time battle the phones steer the battle with the movement finger itself.
#include "pad-native-game.h"
#include <atomic>
#include <cstring>
extern "C" {
#include "controller_actions.h"
}
int real_time_active(void);
#if defined(__ANDROID__) && defined(REINCOMP_PAD_PROBE)
// Test builds only: a pad with no controller. debug.reincomp.vpad = "buttons x y" (XInput bits; the stick
// right and up) stands for a connected controller over the game; Y also goes to Bunker's core, as the
// controller code sends it. The focus trace goes to the app's external files folder (adb can read it).
#include <android/log.h>
#include <sys/stat.h>
#include <sys/system_properties.h>
#endif

namespace reincomp::mobile_pad {
// The input side's flags.
enum : unsigned { Connected=1, Aiming=2, Pointer=4, OtherFinger=8, Walk=16, Flying=32, Covered=64 };
// Owned beyond the XInput buttons: the movement stick.
enum : unsigned { Stick=0x10000 };

struct Shared {
    std::atomic<uint32_t> held{0}, pressed{0}, flags{0};
    std::atomic<uint64_t> stick{0}, ring{0};
    std::atomic<uint32_t> owned{0};
    std::atomic<uint64_t> park{0};
    std::atomic<uint32_t> parkSerial{0};
    // controller.conf's path, written rarely by the UI thread.
    char path[1024]{};
    std::atomic<uint32_t> pathSerial{0};
};
inline Shared &shared() { static Shared s; return s; }
inline uint64_t pack(float a,float b) {
    uint32_t x,y;
    std::memcpy(&x,&a,4); std::memcpy(&y,&b,4);
    return uint64_t(x)<<32 | y;
}
inline void unpack(uint64_t v,float &a,float &b) {
    const uint32_t x=uint32_t(v>>32), y=uint32_t(v);
    std::memcpy(&a,&x,4); std::memcpy(&b,&y,4);
}

// The UI thread: the controller as it stands. buttons: XInput bits, only those the game side owned when last
// asked (the rest stay the UI thread's). x, y: the movement stick past its dead zone, right and up positive.
// ring: where the ring stands, shares of the screen from the bottom left. Returns what the game side owns now
// (buttons, plus Stick); park, when not null: where the focused control stands (shares from the bottom left)
// and a number that changes with each new place.
inline unsigned input(unsigned buttons,float x,float y,float ringX,float ringY,unsigned flags,float *park) {
    auto &s=shared();
    const uint32_t before=s.held.exchange(buttons,std::memory_order_acq_rel);
    s.pressed.fetch_or(buttons&~before,std::memory_order_acq_rel);
    s.stick.store(pack(x,y),std::memory_order_release);
    s.ring.store(pack(ringX,ringY),std::memory_order_release);
    s.flags.store(flags,std::memory_order_release);
    if (park) {
        unpack(s.park.load(std::memory_order_acquire),park[0],park[1]);
        park[2]=float(s.parkSerial.load(std::memory_order_acquire));
    }
    return s.owned.load(std::memory_order_acquire);
}
inline void settings(const char *path) {
    auto &s=shared();
    if (!path) path="";
    if (!std::strncmp(s.path,path,sizeof s.path)) return;
    std::strncpy(s.path,path,sizeof s.path-1);
    s.pathSerial.fetch_add(1,std::memory_order_release);
}

// Unity's thread, once a frame.
inline void frame(pad_native_game::Resolve resolve,uint64_t ms) {
    auto &s=shared();
    pad_native_game::start(resolve);
    static uint64_t nextSettings=0;
    static uint32_t pathSeen=0;
    if (ms>=nextSettings || s.pathSerial.load(std::memory_order_acquire)!=pathSeen) {
        nextSettings=ms+1000;
        pathSeen=s.pathSerial.load(std::memory_order_acquire);
        if (s.path[0]) pad_native_game::configureFrom(s.path);
    }
    unsigned flags=s.flags.load(std::memory_order_acquire);
#if defined(__ANDROID__) && defined(REINCOMP_PAD_PROBE)
    bool probing=false;
    unsigned probeButtons=0;
    float probeX=0, probeY=0;
    {
        char text[PROP_VALUE_MAX]{};
        static const bool traced=[]{
            std::string folder=PAD_FOCUS_LOG;
            const auto slash=folder.rfind('/');  // a bare file name has no folder to make
            if (slash!=std::string::npos && slash>0) {
                folder.resize(slash);
                for (size_t at=1; (at=folder.find('/',at))!=std::string::npos; ++at) mkdir(folder.substr(0,at).c_str(),0777);
                mkdir(folder.c_str(),0777);
            }
            return setenv("REINCOMP_PAD_FOCUS_TRACE","1",0)==0;
        }();
        (void)traced;
        if (__system_property_get("debug.reincomp.vpad",text)>0 && std::sscanf(text,"%u %f %f",&probeButtons,&probeX,&probeY)>=1) {
            probing=true;
            flags=Connected;
            static unsigned lastY=0;
            if ((probeButtons&pad_native::Y) && !lastY) bunker_pad_request(PAD_BTN_Y);
            lastY=probeButtons&pad_native::Y;
        }
    }
#endif
    PadState state{};
    bunker_pad_state(&state);
    pad_native::Input in;
    in.ms=ms;
    in.connected=(flags&Connected)!=0;
    in.covered=(flags&Covered)!=0;
    in.flying=(flags&Flying)!=0;
    in.screen=state.screen;
    in.playing=real_time_active()!=0;
    in.aiming=(flags&Aiming)!=0;
    in.pointer=(flags&Pointer)!=0;
    in.otherFinger=(flags&OtherFinger)!=0;
    in.walk=(flags&Walk)!=0 || state.walking;
    in.buttons=s.held.load(std::memory_order_acquire)|s.pressed.exchange(0,std::memory_order_acq_rel);
    unpack(s.stick.load(std::memory_order_acquire),in.x,in.y);
#if defined(__ANDROID__) && defined(REINCOMP_PAD_PROBE)
    if (probing) { in.buttons=probeButtons&(pad_native::Arrows|pad_native::A|pad_native::B); in.x=probeX; in.y=probeY; }
#endif
    unpack(s.ring.load(std::memory_order_acquire),in.ringX,in.ringY);
    // The field only (see above): elsewhere the stick stays the movement finger.
    const bool field=in.screen==pad_native::Field && !in.playing;
    if (!field) in.x=in.y=0;
    static pad_native::Router router;
    const auto &game=pad_native_game::game();
    // The focus is asked about every frame, so that what A and the D-pad mean is known before they are pressed.
    static float lastPark[2]{-1,-1};
    pad_native::Output out;
    unsigned buttons=in.buttons;
    const bool usable=in.connected && !in.covered && !in.flying;
    int focusResult=0;
    if (usable && (in.screen==pad_native::Menus || in.screen==pad_native::Battle || field)) {
        pad_native::Game asking=game;
        static int answered=0;
        static bool asked=false;
        asking.focus=[](int direction,int confirm,int place,const float *from,float *at){
            asked=true;
            return answered=pad_native_game::DesktopPadFocus(direction,confirm,place,from,at);
        };
        // The router asks on a press (and every frame on the field); otherwise ask with no press, so the
        // answer stays current.
        answered=0; asked=false;
        router.focus(asking,in,buttons,out);
        if (!asked) {
            float at[2];
            const float from[2]={in.ringX,in.ringY};
            answered=pad_native_game::DesktopPadFocus(0,0,in.screen==pad_native::Battle?2:in.screen==pad_native::Field?1:0,from,at);
            if (answered&1) { out.park=true; out.parkX=at[0]; out.parkY=at[1]; }
        }
        focusResult=answered;
    } else router.focus(game,in,buttons,out);
    pad_native::Output moved;
    router.move(game,in,buttons,moved);
    unsigned owned=0;
    if (usable) {
        if (in.screen==pad_native::Menus || focusResult) owned|=pad_native::Arrows;
        if (focusResult&1) owned|=pad_native::A;
        if (in.screen==pad_native::Menus) {
            using namespace pad_native_game::desktop_focus;
            for (auto &item:items) if (item.kind!=Slide && nameOf(item.object)=="back_button") { owned|=pad_native::B; break; }
        }
        if (field && moved.stickTaken && pad_native_game::desktop_move::mode()) owned|=Stick|pad_native::Arrows;
    }
    s.owned.store(owned,std::memory_order_release);
#if defined(__ANDROID__) && defined(REINCOMP_PAD_PROBE)
    static unsigned lastOwned=~0u;
    static int lastResult=-1;
    if (owned!=lastOwned || focusResult!=lastResult || (in.buttons && probing))
        __android_log_print(ANDROID_LOG_INFO,"reincomp-pad","screen=%d buttons=%x focus=%d owned=%x park=%d %.3f,%.3f stick=%.2f,%.2f taken=%d",
                            in.screen,in.buttons,focusResult,owned,int(out.park),out.parkX,out.parkY,in.x,in.y,int(moved.stickTaken));
    lastOwned=owned; lastResult=focusResult;
#endif
    if (out.park && (out.parkX!=lastPark[0] || out.parkY!=lastPark[1])) {
        lastPark[0]=out.parkX; lastPark[1]=out.parkY;
        s.park.store(pack(out.parkX,out.parkY),std::memory_order_release);
        s.parkSerial.fetch_add(1,std::memory_order_acq_rel);
    }
    if (!out.park) lastPark[0]=lastPark[1]=-1;
}
}  // namespace reincomp::mobile_pad

// iOS (LunarPad.m) calls these directly; Android through PadInput's natives below.
extern "C" unsigned reincomp_pad_native(unsigned buttons,float x,float y,float ring_x,float ring_y,unsigned flags,float *park) {
    return reincomp::mobile_pad::input(buttons,x,y,ring_x,ring_y,flags,park);
}
extern "C" void reincomp_pad_settings(const char *path) { reincomp::mobile_pad::settings(path); }
#ifdef __ANDROID__
#include <jni.h>
extern "C" JNIEXPORT jint JNICALL Java_org_veritr1x_bunker_PadInput_nativePad(
        JNIEnv *env,jclass,jint buttons,jfloat x,jfloat y,jfloat ringX,jfloat ringY,jint flags,jfloatArray park) {
    float values[3]{};
    const unsigned owned=reincomp::mobile_pad::input(unsigned(buttons),x,y,ringX,ringY,unsigned(flags),values);
    if (park) env->SetFloatArrayRegion(park,0,3,values);
    return jint(owned);
}
extern "C" JNIEXPORT void JNICALL Java_org_veritr1x_bunker_PadInput_nativePadSettings(JNIEnv *env,jclass,jstring path) {
    const char *text=path ? env->GetStringUTFChars(path,nullptr) : nullptr;
    reincomp::mobile_pad::settings(text);
    if (text) env->ReleaseStringUTFChars(path,text);
}
#endif
