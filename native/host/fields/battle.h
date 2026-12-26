#pragma once
#include "chapter.h"

namespace reincomp::field {
// Attach a mod skin to a live formation. Both rigs share the same limb
// axes. Read each joint in its parent's space, including the animation's
// root motion. The simulation, colliders and animation graph stay intact.
struct Cast {
    static constexpr const char *names[]={
        "center","spine1","spine2","spine3","neck","head",
        "left_shoulder","left_arm","left_forearm","left_hand",
        "right_shoulder","right_arm","right_forearm","right_hand",
        "hip","left_upleg","left_leg","left_foot","left_toe",
        "right_upleg","right_leg","right_foot","right_toe","root"
    };
    [[maybe_unused]] static constexpr int parentId[]={23,0,1,2,3,4,3,6,7,8,3,10,11,12,0,14,15,16,17,14,19,20,21};
    std::array<P,24> source{};
    P actor=nullptr;
    std::vector<P> masked;
#ifdef REINCOMP_HANDHELD_SCENE
    // The game binds its formation while renderers are still disabled. Keep
    // every part of this model, including inactive children, and only restore
    // parts that we actually suppressed once the wave became visible.
    std::vector<uint8_t> suppressed;
    void collect(P model,P type) {
        std::vector<P> stack{model};
        while(!stack.empty()) {
            P t=stack.back();stack.pop_back();
            if(auto r=component(object(t),type))masked.push_back(r);
            int count=FIELD_ENGINE("Transform::get_childCount",int(*)(P))(t);
            for(int i=0;i<count;++i)
                if(auto child=FIELD_ENGINE("Transform::GetChild",P(*)(P,int))(t,i))stack.push_back(child);
        }
    }
    // This build retains the animated transforms but strips the bones getter.
    static P child(P t,const char *name) {
        if(!t)return nullptr;
        int count=FIELD_ENGINE("Transform::get_childCount",int(*)(P))(t);
        for(int i=0;i<count;i++) {
            auto item=FIELD_ENGINE("Transform::GetChild",P(*)(P,int))(t,i);
            if(item && nodeName(item)==name)return item;
        }
        return nullptr;
    }
    void findJoints(P model) {
        // The rig root and the rendered geometry are siblings. Follow the
        // known parent chain to avoid similarly named accessory transforms.
        auto parent=FIELD_ENGINE("Transform::GetParent",P(*)(P))(model);
        source.back()=child(parent,names[23]);
        for(size_t i=0;i<source.size()-1;i++)
            source[i]=child(source[parentId[i]],names[i]);
    }
#endif
    bool bind(World &w,const Binding &binding) {
        auto &id=binding.model;
        auto path=std::string(binding.enemy?"/containers/wave1/":"/containers/battle_common/")+
                  id+"(Clone)/model_root/dc_"+id+"/model_root";
        auto model=find(path.c_str());
        if(!model)return false;
        auto anchor=tr(model);
        auto type=klass("SkinnedMeshRenderer");
#ifdef REINCOMP_HANDHELD_SCENE
        findJoints(anchor);
        collect(anchor,type);
        if(masked.empty()){source={};return false;}
        suppressed.assign(masked.size(),0);
#else
        for(auto renderer:instances(type)) {
            auto t=transform(renderer);
            if(!under(t,anchor))continue;
            if(nodeName(t)=="geo_bodyall") {
                auto bones=FIELD_ENGINE("SkinnedMeshRenderer::get_bones",P(*)(P))(renderer);
                if(!bones){masked.clear();source={};return false;}
                for(unsigned i=0;i<U::read<unsigned>(bones,24);++i) {
                    P bone=U::read<P>(bones,32+sizeof(P)*i);
                    if(!bone)continue;
                    auto name=nodeName(bone);
                    for(size_t j=0;j<source.size();++j)if(name==names[j])source[j]=bone;
                }
            }
            if(!FIELD_ENGINE("Renderer::get_forceRenderingOff",uint8_t(*)(P))(renderer))masked.push_back(renderer);
        }
#endif
        for(auto t:source)if(!t){source={};masked.clear();return false;}
        for(auto t:source)w.keep(t);
        actor=w.keep(model);
        for(auto r:masked){
            w.keep(r);
#ifndef REINCOMP_HANDHELD_SCENE
            FIELD_ENGINE("Renderer::set_forceRenderingOff",void(*)(P,uint8_t))(r,1);
#endif
        }
        return true;
    }
    void restore() {
#ifdef REINCOMP_HANDHELD_SCENE
        if(actor)for(size_t i=0;i<masked.size();++i)
            if(suppressed[i])render(masked[i],true);
        suppressed.clear();
#else
        for(auto r:masked)if(alive(r))
            FIELD_ENGINE("Renderer::set_forceRenderingOff",void(*)(P,uint8_t))(r,0);
#endif
        masked.clear();
    }
    void capture(Target &target) {
        target={};
        if(!actor)return;
#ifdef REINCOMP_HANDHELD_SCENE
        for(size_t i=0;i<masked.size();++i) {
            auto r=masked[i];
            if(alive(r)&&enabled(r)) {
                render(r,false);
                suppressed[i]=1;
            }
        }
#endif
        bool shown=active(actor);
        if(shown)for(auto t:source)if(!alive(t)){shown=false;break;}
        target.found=1;
        target.visible=shown;
        if(!shown)return;
        for(size_t i=0;i<source.size();++i)
            target.joints[i]={position(source[i]),rotation(source[i])};
    }
};
// A battle overlay only follows the existing set and the current formation.
// It has no entry points for scene progress, damage, rewards or targeting.
struct BattleView {
    P environment=nullptr,gimmick=nullptr;
    std::vector<P> hidden;
    float elapsed=0,retry=0;
    std::array<Cast,2> actors{};
    struct Badge {
#ifdef REINCOMP_HANDHELD_SCENE
        Overlay portrait;
        void fit(World &w,const char *path,const char *asset) {
            if(alive(portrait.original) && alive(portrait.child)) {
                portrait.show();
                return;
            }
            auto go=find(path);
            if(go)portrait.attach(w,component(go,klass("Image","UnityEngine.UI")),asset);
        }
        void restore() {portrait.restore();}
#else
        P image=nullptr,sprite=nullptr,original=nullptr;
        void fit(World &w,const char *path,const char *asset) {
            if(!image) {
                auto go=find(path);
                if(!go)return;
                image=w.keep(component(go,klass("Image","UnityEngine.UI")));
                sprite=picture(w,loadImage(w,file(asset),true));
                FIELD_ENGINE("Object::set_hideFlags",void(*)(P,int))(sprite,32);
            }
            if(!alive(image)||!alive(sprite))return;
            static auto cls=klass("Image","UnityEngine.UI");
            auto current=unity.call(unity.method(cls,"get_sprite"),image);
            if(current!=sprite) {
                if(current && current!=original)original=w.keep(current);
                unity.call(unity.method(cls,"set_sprite",1),image,{sprite});
            }
        }
        void restore() {
            if(!alive(image))return;
            auto imageType=klass("Image","UnityEngine.UI");
            if(unity.call(unity.method(imageType,"get_sprite"),image)==sprite)
                unity.call(unity.method(imageType,"set_sprite",1),image,{alive(original)?original:nullptr});
        }
#endif
    };
    std::array<Badge,2> badges;
    void mask(World &world,P t,P type) {
        if(!t)return;
        for(P r:instances(type))if(enabled(r)&&under(transform(r),t)) {
            hidden.push_back(world.keep(r));render(r,false);
        }
    }
    void restore() {
        for(auto &badge:badges)badge.restore();
        for(auto &actor:actors)actor.restore();
        for(auto r:hidden)render(r,true);
    }
    void open(World &world,P stage) {
        world.layer=0;world.open(false);
        environment=world.keep(stage);
        mask(world,tr(stage),klass("MeshRenderer"));
    }
    bool capture(World &world,const SceneSpec &spec,Input &in) {
        if(!gimmick)if(auto go=find(spec.prop().c_str())){
            gimmick=world.keep(go);
            mask(world,tr(go),klass("SkinnedMeshRenderer"));
        }
        for(auto r:hidden)if(alive(r)&&enabled(r))render(r,false);
        bool on=active(environment);
        visible(world.root,on);
        if(!on)return false;
        in.scaledTime=std::clamp(FIELD_ENGINE("Time::get_deltaTime",float(*)())(),0.f,.1f);
        elapsed+=in.scaledTime;
        bool search=elapsed>=retry && elapsed<6;
        for(unsigned i=0;i<spec.actors.size();++i) {
            auto &binding=spec.actors[i];
            if(search && !actors[i].actor)actors[i].bind(world,binding);
            actors[i].capture(in.actors[i]);
            if(elapsed<8 && !binding.portrait.empty()) {
                constexpr auto ally="/containers/battle_common/turnbattle_hud_canvas/turnbattle_hud_root/ally_root/"
                    "ally_status3/button_costume_skill/status_character_mask/status_character";
                constexpr auto enemy="/containers/battle_common/turnbattle_hud_canvas/turnbattle_hud_root/enemy_root/"
                    "enemy_status/contents/status_character";
                badges[i].fit(world,binding.enemy?enemy:ally,binding.portrait.c_str());
            }
        }
        if(search)retry=elapsed+.22f;
        return true;
    }
};
} // namespace reincomp::field
