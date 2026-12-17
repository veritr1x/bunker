#pragma once

#include "real_time_scene.h"
#include "real_time_orders.h"

namespace bunker::battle {

// A second finger on the controls must never displace the steering finger.
// The game's normal Pan gesture owns movement. Feed that same detector only
// for a neutral backstep or a drag the native recognizer missed (for example
// when Attack went down first).
struct Pan {
    Object type{}, find{}, dataClass{}, ctor{}, direction{}, level{}, start{}, change{}, end{}, active{}, read{};
    uint32_t handle=0, data=0;
    Point last{};
    bool steering=false;
    void init(Unity &u) {
        auto detector=u.klass("Dark.Game.TurnBattle","TurnBattleGesturePanDetector");
        type=u.type(detector);
        find=u.method(u.klass("UnityEngine","Object"),"FindObjectsOfType",1);
        start=u.method(detector,"GestureOnBegin",1);
        change=u.method(detector,"GestureOnRecognize",1);
        end=u.method(detector,"GestureOnEnd",1);
        active=u.method(detector,"IsRecognizing");
        read=u.method(detector,"GetCurrentInputDirection");
        dataClass=u.klass("Adam.Framework.HumanInterfaceDevice.Gesture","GesturePanData");
        ctor=u.method(dataClass,".ctor");
        direction=u.method(dataClass,"set_Direction",1);
        level=u.method(dataClass,"set_PanLevel",1);
    }
    void release(Unity &u) {
        if (handle) u.gchandle_free(handle);
        if (data) u.gchandle_free(data);
        handle=data=0;
        steering=false;
    }
    void apply(Unity &u,Point stick,bool dash) {
        const bool drag=stick.x!=0 || stick.y!=0;
        if (!drag && !dash && !steering) return;
        auto detector=handle ? u.gchandle_get_target(handle) : nullptr;
        if (!Unity::read<Object>(detector,16)) {
            release(u);
            auto found=u.call(find,nullptr,{type});
            if (Unity::read<uintptr_t>(found,24)!=1) return;
            detector=Unity::read<Object>(found,32);
            if (!detector) return;
            handle=u.gchandle_new(detector,0);
            if (!handle) return;
        }
        bool moving=u.value<bool>(u.call(active,detector));
        auto current=u.value<Point>(u.call(read,detector));
        if (!moving || current.x!=last.x || current.y!=last.y) steering=false;
        if (moving && !steering) return;
        auto packet=data ? u.gchandle_get_target(data) : nullptr;
        if (!drag && !dash) {
            if (steering) u.call(end,detector,{packet});
            steering=false;
            return;
        }
        if (!packet) {
            packet=u.object_new(dataClass);
            if (!packet) return;
            u.call(ctor,packet);
            data=u.gchandle_new(packet,0);
            if (!data) return;
        }
        last=drag ? stick : Point{0,-1};
        u.set(direction,packet,last);
        u.set(level,packet,2);
        if (!steering) u.call(start,detector,{packet});
        u.call(change,detector,{packet});
        steering=true;
    }
};

struct Handheld {
    Unity u{};
    Object count{}, touch{}, focused{};
    size_t finger{}, position{}, phase{};
    Pan pan;
    TouchKeys contacts;
    Controls keys;
    int stickId=-1;
    Point origin{}, stick{};
    bool seen=false;
    bool init(Resolve api,Log log) {
        if (!u.init(api,log)) return false;
        auto input=u.klass("UnityEngine","Input");
        auto app=u.klass("UnityEngine","Application");
        if (app) focused=u.class_get_method_from_name(app,"get_isFocused",0);
        count=u.method(input,"get_touchCount");
        touch=u.method(input,"GetTouch",1);
        auto info=u.klass("UnityEngine","Touch");
        // Field offsets refer to the boxed Touch returned by runtime_invoke.
        finger=u.offset(info,"m_FingerId");
        position=u.offset(info,"m_Position");
        phase=u.offset(info,"m_Phase");
        pan.init(u);
        return !u.failed;
    }
    void clear() {
        keys={};
        contacts={};
        stickId=-1;
        stick={};
        pan.apply(u,{},false);
        pan.release(u);
    }
    void contact(const TouchLayout &layout,int id,Point p,int state) {
        if (state==0 && id>=0) {
            unsigned hit=keys.state.bar.hit(p.x,p.y,int(layout.width*layout.scale+.5f),int(layout.height*layout.scale+.5f));
            if (hit) {
                if (!keys.pending.cancel) keys.pending.techniques|=hit;
                return;
            }
        }
        contacts.contact(layout,id,p.x,p.y,state);
        if (state<0 || state>=3 || id<0) return;
        if (!state && stickId<0 && p.x<layout.width*layout.scale*.5f &&
            (p.y>=layout.scale*160 || p.x<layout.width*layout.scale*.14f)) {
            stickId=id;
            origin=p;
        }
        if (stickId!=id) return;
        seen=true;
        float dx=p.x-origin.x,dy=p.y-origin.y;
        float len=std::sqrt(dx*dx+dy*dy);
        if (len>layout.scale*16) stick={dx/len,dy/len};
    }
    void sample(Scene &scene,uint64_t now,bool covered=false) {
        auto &view=scene.view;
        if (!keys.active(now) || !view.visible || !view.v.touch || covered || (focused && !u.value<bool>(u.call(focused)))) {
            keys.sample(now,false,0,false,0);
            contacts={};
            stickId=-1;
            view.touched=0;
            pan.apply(u,{},false);
            return;
        }
        contacts.begin();
        seen=false;
        stick={};
        int n=std::clamp(u.value<int>(u.call(count)),0,10);
        for (int i=0;i<n;++i) {
            auto t=u.call(touch,nullptr,{&i});
            if (t) contact(view.touchUI,Unity::read<int>(t,finger),Unity::read<Point>(t,position),Unity::read<int>(t,phase));
        }
        if (!seen) stickId=-1;
        view.touched=contacts.finish();
        keys.sample(now,true,view.touched,false,0);
        pan.apply(u,stick,scene.state.dashLeft && !scene.state.cleared);
    }
};
} // namespace bunker::battle
