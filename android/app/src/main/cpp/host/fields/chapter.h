#pragma once
#include "asset.h"
#include <atomic>

namespace reincomp::field {
#ifdef REINCOMP_HANDHELD_SCENE
// The mobile players keep RawImage but omit Sprite.Create. The texture belongs
// to the mod. Reuse the game's rect, mask and layout, leaving its sprite alone.
inline P rawImage(World &w,P go,P texture) {
    static auto raw=klass("RawImage","UnityEngine.UI");
    static auto set=unity.method(raw,"set_texture",1);
    auto image=w.keep(add(go,raw));
    unity.call(set,image,{texture});
    if(unity.failed)throw std::runtime_error("Could not bind the quest texture");
    return image;
}
struct Overlay {
    P original=nullptr,child=nullptr;
    bool wasEnabled=false;
    void show() {
        if(alive(original) && alive(child) && FIELD_ENGINE("Behaviour::get_enabled",uint8_t(*)(P))(original))
            FIELD_ENGINE("Behaviour::set_enabled",void(*)(P,uint8_t))(original,0);
    }
    void restore() {
        if(alive(child))visible(child,false);
        if(alive(original))FIELD_ENGINE("Behaviour::set_enabled",void(*)(P,uint8_t))(original,wasEnabled);
        *this={};
    }
    void attach(World &w,P image,const char *asset) {
        if(!alive(image))return;
        if(original==image && alive(child)){show();return;}
        restore();
        auto go=w.node("External artwork",transform(image));
        w.resources.push_back(go);
        visible(go,false);
        auto rect=w.keep(add(go,klass("RectTransform")));
        local(rect,{});
        size(rect,{1,1,1});
        V2 zero{},one{1,1};
        FIELD_ENGINE("RectTransform::set_anchorMin_Injected",void(*)(P,V2*))(rect,&zero);
        FIELD_ENGINE("RectTransform::set_anchorMax_Injected",void(*)(P,V2*))(rect,&one);
        FIELD_ENGINE("RectTransform::set_sizeDelta_Injected",void(*)(P,V2*))(rect,&zero);
        FIELD_ENGINE("RectTransform::set_anchoredPosition_Injected",void(*)(P,V2*))(rect,&zero);
        auto raw=rawImage(w,go,loadImage(w,file(asset),true));
        static auto raycast=unity.method(klass("Graphic","UnityEngine.UI"),"set_raycastTarget",1);
        unity.set(raycast,raw,false);
        original=w.keep(image);
        wasEnabled=FIELD_ENGINE("Behaviour::get_enabled",uint8_t(*)(P))(image);
        child=go;visible(child,true);show();
    }
};
#else
inline P picture(World &w,P texture) {
    auto width=FIELD_ENGINE("Texture::GetDataWidth",int(*)(P))(texture);
    auto height=FIELD_ENGINE("Texture::GetDataHeight",int(*)(P))(texture);
    float r[4]={0,0,float(width),float(height)},pivot[2]={.5f,.5f},border[4]={};
    auto create=FIELD_ENGINE("Sprite::CreateSprite_Injected",P(*)(P,float*,float*,float,unsigned,int,float*,uint8_t));
    return w.resource(create(texture,r,pivot,100.f,0,0,border,0));
}
#endif
inline P member(P obj,const char *name) {
    if(!obj)return nullptr;
    auto offset=unity.offset(unity.object_get_class(obj),name);
    return offset?U::read<P>(obj,offset):nullptr;
}

struct Veil {
    P group=nullptr;
    bool added=false,blocks=false;
    float alpha=0;
    void mask(World &w,P go) {
        if(!go)return;
        static auto canvas=klass("CanvasGroup");
        group=component(go,canvas);
        added=!group;
        if(added)group=add(go,canvas);
        w.keep(group);
        alpha=FIELD_ENGINE("CanvasGroup::get_alpha",float(*)(P))(group);
        blocks=FIELD_ENGINE("CanvasGroup::get_blocksRaycasts",uint8_t(*)(P))(group);
        FIELD_ENGINE("CanvasGroup::set_alpha",void(*)(P,float))(group,0.f);
        FIELD_ENGINE("CanvasGroup::set_blocksRaycasts",void(*)(P,uint8_t))(group,0);
    }
    void restore() {
        if(alive(group)) {
            FIELD_ENGINE("CanvasGroup::set_alpha",void(*)(P,float))(group,alpha);
            FIELD_ENGINE("CanvasGroup::set_blocksRaycasts",void(*)(P,uint8_t))(group,blocks);
            if(added)destroy(group);
        }
        *this={};
    }
};
// Only publish the identity of the view from the guest hook. Look it up
// among live instances on the next Unity frame before touching any field.
struct Chapter {
    std::atomic<uintptr_t> request{0},painting{0},owner{0};
    std::atomic<bool> changed{false};
    World assets;
    Veil duration,exchange;
#ifdef REINCOMP_HANDHELD_SCENE
    Overlay cover;
#endif
    P view=nullptr;
    int retry=0;
    void select(uintptr_t ptr) {
        request.store(ptr);changed.store(true);
    }
    void detach() {
#ifdef REINCOMP_HANDHELD_SCENE
        cover.restore();
#endif
        owner.store(0);
        painting.store(0);
        duration.restore();exchange.restore();
        assets.close();view=nullptr;
    }
    void frame(const char *art) {
        if(view&&!alive(view))detach();
        if(changed.exchange(false)) {
            detach();retry=request.load()?600:0;
        }
        if(!retry)return;
        --retry;
        auto go=find("/containers/window_system/event_quest_top/all/right_parts/contents/event_quest");
        if(!go)return;
        {
            static auto window=klass("EventQuestView","Dark.View.UserInterface.Outgame");
            auto item=component(go,window);
            if(uintptr_t(item)!=request.load())return;
            auto banner=member(item,"_eventBanner");
            if(!alive(banner))return;
#ifdef REINCOMP_HANDHELD_SCENE
            auto image=member(banner,"_eventBanner");
            if(!alive(image))return;
            retry=0;view=assets.keep(item);
            cover.attach(assets,image,art);
#else
            retry=0;view=assets.keep(item);
            auto sprite=picture(assets,loadImage(assets,file(art),true));
            painting.store(uintptr_t(sprite));
            owner.store(uintptr_t(banner));
            auto cls=unity.object_get_class(banner);
            unity.call(unity.method(cls,"OnLoadEventBanner",1),banner,{sprite});
#endif
            duration.mask(assets,member(item,"_termObject"));
            auto jump=member(item,"_eventJumpButton");
            if(jump)exchange.mask(assets,object(jump));
        }
    }
};
} // namespace reincomp::field
