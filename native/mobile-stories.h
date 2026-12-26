#pragma once
// Compiled into Bunker's ARM64 player. The mod only supplies the same local
// scene index and content-addressed media that the desktop player reads.
#include "mods/mod_story.h"
#include <atomic>
#include <cstdlib>
#include <cstring>
#ifdef REINCOMP_FIELD_VM
#include "host/fields/handheld.h"
#include "host/fields/game_runtime.h"
extern "C" {
#include "input/controller_actions.h"
}
#endif

namespace reincomp::stories {
// A field needs a whole drag from one finger. A second finger, a missing
// contact or a focus change cancels it and must never become an interaction.
struct Contact {
    int finger=-1;
    bool press=false,release=false,cancel=false;

    void sample(int count,int id,int phase,bool inactive) {
        cancel=inactive || count>1 || phase==4 || (finger>=0 && (count!=1 || id!=finger));
        press=!cancel && count==1 && id>=0 && phase==0;
        if(press)finger=id;
        release=!cancel && id>=0 && id==finger && phase==3;
        if(cancel || release)finger=-1;
    }
};

struct Tap {
    int finger=-1;
    float originX=0, originY=0;
    bool cancelled=false;

    // Unity touch phases: began, moved, stationary, ended, cancelled. Consume
    // a tap once, on release. A scroll through Subquests must stay a scroll.
    void sample(Input &input,int id,int phase,float x,float y,bool opened) {
        input.x=x;
        input.y=y;
        if (phase==0) {
            finger=id;
            originX=x;
            originY=y;
            cancelled=false;
            input.click=!opened;
        }
        if (id!=finger) return;
        float slop=std::max(5.f,input.height*.015f);
        cancelled|=std::abs(x-originX)>slop || std::abs(y-originY)>slop;
        if (cancelled && opened && phase<3) {
            float range=std::max(1.f,input.height*.10f);
            input.dragX=std::clamp((x-originX)/range,-1.f,1.f);
            input.dragY=std::clamp((y-originY)/range,-1.f,1.f);
        }
        if (phase>=3) {
            input.release=phase==3 && !cancelled;
            input.click=opened && input.release;
            finger=-1;
        }
    }
};

struct MobileStories {
    // The app-private path is fixed for the life of the player. The iOS
    // launcher can switch between local and remote servers in that process.
    Path tools,saves;
    std::atomic<bool> local{false};
    Player player;
    Tap tap;
    Unity u{};
    Object width{},height{},count{},getTouch{},focused{};
    size_t finger{},position{},phase{};
    uint64_t previous=0,checkAfter=0;
    bool ready=false,failed=false,book=false;
#ifdef REINCOMP_FIELD_VM
    reincomp::field::Handheld stage;
    bool staged=false;
    Contact contact;
#endif

    void configure(const char *path) {
        if (path && *path && tools.empty()) tools=path;
        local.store(path && *path && tools==path);
    }
    bool bind(Player::Resolve resolve,Player::Log log) {
        if (!u.init(resolve,log)) return false;
        auto screen=u.klass("UnityEngine","Screen");
        width=u.method(screen,"get_width");
        height=u.method(screen,"get_height");
        auto input=u.klass("UnityEngine","Input");
        count=u.method(input,"get_touchCount");
        getTouch=u.method(input,"GetTouch",1);
        auto touch=u.klass("UnityEngine","Touch");
        finger=u.offset(touch,"m_FingerId");
        position=u.offset(touch,"m_Position");
        phase=u.offset(touch,"m_Phase");
        auto app=u.klass("UnityEngine","Application");
        if (app) focused=u.class_get_method_from_name(app,"get_isFocused",0);
        return !u.failed;
    }
    void reset() {
#ifdef REINCOMP_FIELD_VM
        stage.close();
        staged=false;
        contact={};
#endif
        if (player.opened) player.close();
        player.returning={};
        if (player.entry.owner.id || player.entry.button.id) player.entry.clear();
        player.touchRoot.clear();
        book=false;
        checkAfter=previous=0;
        tap={};
    }
    void frame(Player::Resolve resolve,Player::Log log,uint64_t now) {
        if (failed) return;
#ifdef REINCOMP_FIELD_VM
        auto &hooks=reincomp::game::runtime();
        static const ReincompSceneHost bridge{resolve,reinterpret_cast<ReincompResolve>(resolve("il2cpp_resolve_icall")),log};
        const auto dir = !local.load()?Path{}:std::getenv("REINCOMP_PLAY_REMOTE")?tools:
            saves.empty()?tools.parent_path()/"saves":saves;
        bool hook=hooks.refresh(dir,bridge);
#endif
        if (!local.load()) {
            if (player.touch()) reset();
            return;
        }
        // A player without any stories needs no Unity input bindings.
        if (now>=checkAfter) {
            checkAfter=now+500;
            std::error_code ec;
            book=std::filesystem::is_regular_file(tools/"external-scenes.bin",ec);
#ifdef REINCOMP_FIELD_VM
            staged=stage.refresh(tools,resolve,log);
#endif
            player.entry.checkAfter=0;
        }
        bool scene=false;
#ifdef REINCOMP_FIELD_VM
        scene=staged || hook;
#endif
        if(!scene && !book && !player.opened && !player.entry.owner.id && !player.entry.button.id)return;
        if (!ready && !(ready=bind(resolve,log))) {
            failed=true;
            log("External stories: touch input unavailable");
            return;
        }
        if (!player.touch()) {
            player.touchRoot=tools;
            player.touchSave=saves.empty()?tools.parent_path()/"saves":saves;
        }
        Input next{};
        next.dt=previous ? std::min(.1f,(now-previous)*.001f) : .016f;
        previous=now;
        next.width=u.value<int>(u.call(width));
        next.height=u.value<int>(u.call(height));
        next.x=player.keys.x;
        next.y=player.keys.y;
        int n=u.value<int>(u.call(count));
        bool inactive=focused && !u.value<bool>(u.call(focused));
        next.inactive=inactive;
        int id=-1,state=-1;
        if (n!=1 || inactive) {
            tap={};
            player.entry.pressed=false;
        } else {
            int index=0;
            if (auto contact=u.call(getTouch,nullptr,{&index})) {
                auto p=Unity::read<bunker::battle::Point>(contact,position);
                id=Unity::read<int>(contact,finger);
                state=Unity::read<int>(contact,phase);
                tap.sample(next,id,state,p.x,p.y,player.opened);
                if (tap.cancelled) player.entry.pressed=false;
            }
        }
        if (u.failed) {
#ifdef REINCOMP_FIELD_VM
            if(hook)hooks.frame(bridge,true);
#endif
            reset();
            failed=true;
            log("External stories: touch input failed");
            return;
        }
#ifdef REINCOMP_FIELD_VM
        if(hook) {
            PadState pad{};
            bunker_pad_state(&pad);
            auto &controls=hooks.controls;
            controls={next.width,next.height,reincomp::game::mobileHeld.load(),next.dt,next.x,next.y,inactive};
            // Keep the two physical contacts independent. Menu hit tests
            // never use the story player's tap-on-release interpretation.
            for(int i=0;i<n && i<2 && !inactive;i++) {
                if(auto point=u.call(getTouch,nullptr,{&i})) {
                    auto p=Unity::read<bunker::battle::Point>(point,position);
                    int ph=Unity::read<int>(point,phase);
                    if(ph<0 || ph>=3)continue;
                    if(!controls.touch){controls.touch=true;controls.x=p.x;controls.y=p.y;}
                    else {controls.second=true;controls.x2=p.x;controls.y2=p.y;}
                }
            }
            if(inactive)reincomp::game::mobileHeld.store(0);
            hooks.frame(bridge,inactive || u.failed || player.opened || pad.screen!=PAD_SCREEN_FIELD ||
                        pad.popover || stage.runner.pending.load()!=0);
        }
        if(staged) {
            contact.sample(n,id,state,inactive);
            ReincompSceneInput controls{};
            controls.width=next.width;controls.height=next.height;
            controls.dt=next.dt;controls.x=next.x;controls.y=next.y;
            controls.inactive=contact.cancel;
            controls.press=contact.press;
            controls.release=contact.release;
            if(stage.render(controls))return;
        } else contact={};
#endif
        if(!book && !player.opened && !player.entry.owner.id && !player.entry.button.id)return;
        player.input(next);
        player.render(resolve,log);
    }
};

inline MobileStories &mobileStories() {
    static MobileStories stories;
    return stories;
}
} // namespace reincomp::stories

extern "C" void reincomp_story_root(const char *path) {
    if (path && !std::strncmp(path,":paired:",8)) {
#ifdef _WIN32
        _putenv_s("REINCOMP_PLAY_REMOTE","1");
#else
        setenv("REINCOMP_PLAY_REMOTE","1",1);
#endif
        path+=8;
    } else {
#ifdef _WIN32
        _putenv_s("REINCOMP_PLAY_REMOTE","");
#else
        unsetenv("REINCOMP_PLAY_REMOTE");
#endif
    }
    reincomp::stories::mobileStories().configure(path);
}

extern "C" void reincomp_story_save(const char *path) {
    auto &dir=reincomp::stories::mobileStories().saves;
    if (path && *path && dir.empty()) dir=path;
}

#if defined(__ANDROID__)
#include <jni.h>
extern "C" JNIEXPORT void JNICALL Java_org_veritr1x_bunker_DisplayPatch_localStoryRoot(
    JNIEnv *env,jclass,jstring path) {
    const char *root=env->GetStringUTFChars(path,nullptr);
    if (!root) return;
    reincomp_story_root(root);
    env->ReleaseStringUTFChars(path,root);
}
#endif
