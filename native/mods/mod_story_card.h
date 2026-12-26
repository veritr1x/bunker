#pragma once
#include "mod_field.h"
#include "mod_level_renderer.h"

namespace reincomp::stories {
// A chapter authored in the same pack already has a native tab and a
// selectable quest. Reuse that row and its clipping, controller focus and
// scroll view. Every component we change is restored when the view changes.
struct ChapterCard {
    using Point=bunker::battle::Point;
    struct Rect { float x,y,w,h; };
    Handle art,hit,original,control,term,exchange;
    struct ExtraRow { Handle item,mask; };
    std::vector<ExtraRow> extra;
    bool imageEnabled=false,controlEnabled=false,showTerm=false,showExchange=false;
    Field cover;
    Media media;
    int chapter=0;
    Object enabled=nullptr;
    static bool alive(Object obj) { return Unity::read<Object>(obj,16)!=nullptr; }

    void reset(View &v) {
        if (!chapter) return;
        auto &u=v.u;
        u.failed=false;
        if (auto b=control.get(u);alive(b)) u.set(enabled,b,controlEnabled);
        if (auto b=original.get(u);alive(b)) u.set(enabled,b,imageEnabled);
        if (auto b=term.get(u);alive(b)) u.set(v.active,b,showTerm);
        if (auto b=exchange.get(u);alive(b)) u.set(v.active,b,showExchange);
        for (Handle *h:{&original,&term,&exchange,&control}) h->reset(u);
        for (Handle *h:{&art,&hit}) {
            if (alive(h->get(u))) h->destroy(v);
            else h->reset(u);
        }
        for (auto &row:extra) {
            row.item.reset(u);
            if (alive(row.mask.get(u))) row.mask.destroy(v);
            else row.mask.reset(u);
        }
        cover.clear(v);
        media.collect(v,true);
        u.failed=false;
        *this={};
    }
    // A chapter has one story entry, even when it has several native
    // encounters. Keep later buttons live for their own OnTap callbacks
    // but do not expose a route around the author's story progression.
    template<class Entry>
    void conceal(Entry &e,Object item) {
        auto &v=e.ui;
        auto &u=v.u;
        if (!chapter) return;
        for (auto &row:extra) if (row.item.get(u)==item) return;
        auto obj=e.call(item,"get_gameObject");
        auto group=u.klass("UnityEngine","CanvasGroup");
        auto mask=v.component(obj,group);
        if (!mask) return;
        auto &row=extra.emplace_back();
        row.item.reset(u,item);
        row.mask.reset(u,mask);
        u.set(u.method(group,"set_alpha",1),mask,0.f);
        u.set(u.method(group,"set_blocksRaycasts",1),mask,false);
    }
    // Use the supplied cover, or render a still from the actual pack.
    Object texture(View &v,const Path &folder,const Book &book,int target,float &aspect) {
        auto &scene=book.scenes.at(target);
        auto &campaign=book.campaigns.at(scene.campaign);
        auto name=campaign.cover.empty()?scene.image:campaign.cover;
        if (!name.empty()) {
            media.dir=folder/"external-files";
            auto &image=media.load(v,name);
            aspect=float(image.w)/image.h;
            if (auto obj=image.object.get(v.u)) return obj;
        }
        auto &level=campaign.screen(target).level;
        if (!level) return nullptr;
        Progress state;
        state.spec=&campaign;
        state.reset();
        Exploration exploration;
        exploration.start(level,state);
        exploration.lens.center=exploration.lens.center+exploration.lens.direction(.52f,.75f);
        exploration.lens.span*=.90f;
        exploration.hero.yaw=exploration.lens.yaw+166;
        cover.allocate(v,true);
        auto pixels=cover.buffer(v);
        LevelRenderer renderer;
        media.dir=folder/"external-files";
        renderer.prepare(campaign,level,[&](auto &name,auto &image,size_t available) {
            media.bitmap(v,name,image,available);
        });
        renderer.render(pixels,cover.pixelWidth,cover.pixelHeight,exploration,state);
        Field::displayColors(pixels,cover.pixelWidth*cover.pixelHeight);
        cover.upload(v);
        aspect=float(Field::width)/Field::height;
        return cover.target.get(v.u);
    }

    template<class Entry>
    void bind(Entry &e,const Path &folder,Object view,Object quest,int id,int target) {
        View &v=e.ui;
        Unity &u=v.u;
        auto image=e.field(e.field(view,"_eventBanner"),"_eventBanner");
        if (!alive(image)) return;
        auto dark=u.klass("Dark.View.UserInterface.Parts","DarkButton");
        bool inactive=false;
        auto button=e.call(quest,"GetComponentInChildren",{u.type(dark),&inactive});
        if (!alive(button)) return;
        if (chapter==id && original.get(u)==image && control.get(u)==button && alive(hit.get(u)) && alive(art.get(u))) {
            u.set(enabled,image,false);
            u.set(enabled,button,false);
            return;
        }
        reset(v);
        auto tr=u.call(v.componentTr,image);
        auto rect=u.value<Rect>(e.call(tr,"get_rect"));
        auto base=u.call(v.componentTr,button);
        auto bounds=u.value<Rect>(e.call(base,"get_rect"));
        if (rect.w<1 || rect.h<1 || bounds.w<1 || bounds.h<1 || u.failed) return;
        auto data=bytes(folder/"external-scenes.bin",16*1024*1024);
        auto book=Reader{data}.decode();
        if (target<0 || target>=int(book.scenes.size()) || book.scenes[target].campaign<0) return;
        chapter=id;
        float aspect=1;
        Object tex=texture(v,folder,book,target,aspect);
        v.scale=1;
        auto poster=v.piece(tr,0,0,rect.w,rect.h,tex?Colour{}:Colour{.14f,.16f,.15f,1.f});
        art.reset(u,poster.obj);
        if (tex) {
            auto raw=v.component(poster.obj,v.inlay.kRaw);
            u.call(v.inlay.setTexture,raw,{tex});
            float ratio=rect.w/(rect.h*aspect);
            float w=std::min(1.f,ratio),h=std::min(1.f,1/ratio);
            u.set(u.method(v.inlay.kRaw,"set_uvRect",1),raw,Rect{(1-w)/2,(1-h)/2,w,h});
            u.set(v.raycast,raw,false);
        }
        auto pad=v.piece(base,0,0,bounds.w,bounds.h,{1,1,1,.002f});
        u.set(v.raycast,pad.graphic,true);
        hit.reset(u,pad.obj);
        if (u.failed) { reset(v); return; }

        auto behaviour=u.klass("UnityEngine","Behaviour");
        enabled=u.method(behaviour,"set_enabled",1);
        auto read=u.method(behaviour,"get_enabled");
        original.reset(u,image);
        imageEnabled=u.value<bool>(u.call(read,image));
        control.reset(u,button);
        controlEnabled=u.value<bool>(u.call(read,button));
        u.set(enabled,image,false);
        u.set(enabled,button,false);
        auto hide=[&](Object obj,Handle &handle,bool &wasActive) {
            if (!alive(obj)) return;
            handle.reset(u,obj);
            wasActive=u.value<bool>(e.call(obj,"get_activeSelf"));
            u.set(v.active,obj,false);
        };
        hide(e.field(view,"_termObject"),term,showTerm);
        hide(e.call(e.field(view,"_eventJumpButton"),"get_gameObject"),exchange,showExchange);
        if (u.failed) reset(v);
    }
};
} // namespace reincomp::stories
