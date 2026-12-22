#pragma once
#include "game_swap.h"
#include <chrono>

namespace reincomp::game {
struct Runtime {
    static double steady() {
        return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
    }
    Actor actor;
    ActorSwap swap;
    double (*clock)()=steady;
    Program program;
    Menu menu;
    Layout layout;
    Controls controls;
    Package pack;
    field::Path source;
    std::filesystem::file_time_type stamp{};
    bool bound=false,failed=false;
    unsigned retry=0;
    bool active() const {return !pack.wasm.empty() && !failed;}

    void release() {
        actor.clear();
        layout.clear();
        menu.clear();
        program={};
    }
    // The caller enters on the Unity thread. Only poll metadata periodically.
    // A broken program stays disabled until its file is replaced or removed.
    bool refresh(const field::Path &dir,const ReincompSceneHost &h) {
        // A swap left behind by a removed program still needs its late actor
        // switched off, with or without a program.
        if(bound && swap.phase==ActorSwap::Phase::Settling) {
            Bindings guard(h,actor.u);
            unsigned now=0;actor.calm(now);
            try {swap.settle(clock(),now);} catch(const std::exception &) {swap.finish(swap.result);}
        }
        if(retry && dir==source) {--retry;return active();}
        retry=29;
        std::error_code ec;
        auto file=dir/"game-v1.bin";
        auto time=dir.empty()?std::filesystem::file_time_type{}:std::filesystem::last_write_time(file,ec);
        if(dir.empty() || ec)time={};
        if(source==dir && stamp==time)return active();
        source=dir;stamp=time;
        try {
            if(bound) {
                Bindings guard(h,actor.u);
                try {swap.abandon(clock());} catch(const std::exception &) {swap.finish(SwapState::Failed);}
                release();
                actor.forget();
            }
            pack={};failed=false;
            if(time==std::filesystem::file_time_type{})return false;
            pack=Package::decode(field::readFile(file,512*1024+maxImageTotal+32768+maxClipBundle));
            if(!bound) {
                verify(h.api && h.engine && actor.bind(h),"No compatible main-game bindings");
                layout.bind(actor.u);
                swap.bind(actor.u,h);
                bound=true;
            }
        } catch(const std::exception &e) {
            failed=true;
            if(h.log)h.log(e.what());
        }
        return active();
    }

    void frame(const ReincompSceneHost &h,bool blocked) {
        if(!active())return;
        Bindings guard(h,actor.u);
        try {
            if(swap.busy()) try {
                unsigned now=0;
                bool calm=actor.calm(now) && !blocked;
                swap.step(clock(),calm,now);
            } catch(const std::exception &e) {
                if(h.log)h.log(e.what());
                swap.finish(SwapState::Failed);
            }
            Input sample{};
            P controller=nullptr,model=nullptr;
            if(blocked || controls.inactive || controls.width<=0 || controls.height<=0 ||
               !actor.observe(sample,controller,model) || (!pack.actor.empty() && pack.actor!=sample.actor)) {
                release();
                return;
            }
            if(actor.controller!=controller || actor.model!=model || actor.sceneId!=sample.scene) {
                release();
                actor.attach(controller,model,sample.scene);
                // Load the pack's clip bundle with the scene rather than on
                // the first press. It stays loaded until the package changes.
                actor.openBundle(pack);
                program.open(pack);
            }
            if(layout.ready)sample.capabilities|=HudLayout;
            sample.animation=actor.animation;sample.costume=actor.costume;
            sample.unavailable=actor.unavailable|menu.unavailable;
            swap.report(sample);
            controls.sample(sample,program);
            const auto before=program.last;
            const auto &out=program.tick(sample,pack);
            actor.apply(out,before,sample,pack);
            layout.apply(out);
            if(out.swap && out.swap!=before.swap)swap.request(out.swap,sample.scene,clock());
            menu.show(out,scale(controls.width,controls.height),pack,sample.capabilities&Image);
        } catch(const std::exception &e) {
            failed=true;
            if(h.log)h.log(e.what());
            field::unity.failed=false;
            try {swap.abandon(clock());} catch(const std::exception &) {swap.finish(SwapState::Failed);}
            try {release();actor.forget();} catch(const std::exception &) {if(h.log)h.log("Game hook cleanup failed");}
        }
    }
};

inline Runtime &runtime() {
    static Runtime r;
    return r;
}

#ifndef REINCOMP_HANDHELD_SCENE
template<class Keys> inline bool input(const Keys &keys) {
    auto &r=runtime();
    r.controls={keys.width,keys.height,keys.gameButtons,keys.dt,keys.x,keys.y,keys.inactive,keys.pointerHeld || keys.click};
    if(!r.active() || keys.inactive || !r.controls.touch)return false;
    float factor=scale(keys.width,keys.height);
    return r.program.hit((keys.x-keys.width*.5f)/factor,(keys.y-keys.height*.5f)/factor)!=0;
}
// Reading pad state keeps Unity scene polling alive for two seconds. Ask
// for it only when an installed program actually needs to run.
template<class Blocked> inline void desktopFrame(const ReincompSceneHost &h,Blocked blocked) {
    auto &r=runtime();
    static const auto directory=[]()->field::Path{
#ifdef _WIN32
        auto base=_wgetenv(L"REINCOMP_PLAYER_DATA");
        constexpr auto leaf="server";
#else
        auto base=std::getenv("REINCOMP_PLAYER_DATA");
        constexpr auto leaf="save";
#endif
        if(!base || !*base)return {};
        auto dir=field::Path(base)/leaf;
        if(std::getenv("REINCOMP_PLAY_REMOTE"))return dir/"shared-mods";
        return std::getenv("REINCOMP_LOCAL_STORIES")?dir:field::Path{};
    }();
    if(!directory.empty() && r.refresh(directory,h))r.frame(h,blocked());
}
#else
// The platform UI thread publishes a logical controller snapshot. No Unity
// objects or interpreter state cross this boundary.
inline std::atomic<uint32_t> mobileHeld{0};
extern "C" void rein_game_buttons(unsigned buttons) {
    unsigned keys=0;
    for(auto [bit,key]:std::array<std::pair<unsigned,Button>,14>{{
        {13,A},{3,B},{1,X},{2,Y},{4,LB},{5,RB},{11,Up},{12,Right},{14,Left},{15,Down},
        {16,Up},{18,Down},{17,Left},{19,Right}}})
        if(buttons & (1u<<bit))keys|=key;
    mobileHeld.store(keys);
}
#endif
} // namespace reincomp::game
