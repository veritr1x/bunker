// Unity's event thread is the only caller. Guests select numbered entries
// from the installed package. They cannot pass names to runtime_invoke.
#pragma once
#include "game_vm.h"
#include "runner.h"

namespace reincomp::game {
using field::resolve;
using field::host;
using field::P;
using field::U;
using field::V;

// CanvasView uses the field host's engine bindings. The built-in game hook can
// run without a field pack, and must not claim that player's engine state.
struct Bindings {
    const ReincompSceneHost *saved=field::host;
    U old=field::unity;
    Bindings(const ReincompSceneHost &h,const U &u) {field::host=&h;field::unity=u;}
    ~Bindings(){field::host=saved;field::unity=old;}
};

struct Menu {
    field::World world;
    field::CanvasView canvas;
    size_t count=0;
    void clear() {
        if(world.root || !world.handles.empty())world.close();
        canvas={};count=0;
    }
    void show(const Output &out,float factor) {
        if(!out.count){field::visible(canvas.root,false);return;}
        if(!field::alive(canvas.root)) {
            clear();
            world.open(false);
            canvas.makeCanvas(world,220);
        }
        // Grow a bounded pool so blinking or conditional UI doesn't create
        // and destroy a Unity canvas on every frame.
        while(count<out.count) {
            auto bg=canvas.box(world,canvas.rect,0,0,100,52);
            auto text=canvas.box(world,bg.t,0,0,100,52,{},nullptr,20);
            canvas.elements.push_back({bg,nullptr,{}});
            canvas.elements.push_back({text,nullptr,{}});
            ++count;
        }
        if(factor!=canvas.scale) {
            FIELD_ENGINE("Canvas::set_scaleFactor",void(*)(P,float))(canvas.canvas,factor);
            canvas.scale=factor;
        }
        for(unsigned i=0;i<count;i++) {
            auto &item=out.widgets[i];
            auto &bg=canvas.elements[2*i],&text=canvas.elements[2*i+1];
            bg.element.show(i<out.count);
            if(i>=out.count)continue;
            auto &before=bg.previous;
            if(item.x!=before.x || item.y!=before.y)bg.element.move(item.x,item.y);
            if(item.width!=before.width || item.height!=before.height) {
                bg.element.dims(item.width,item.height);
                text.element.dims(item.width-8,item.height);
            }
            auto c=item.color;
            field::Color color{(c>>24)/255.f,((c>>16)&255)/255.f,((c>>8)&255)/255.f,(c&255)/255.f};
            if(!before.width || std::memcmp(&color,&before.color,sizeof color))
                field::unity.set(canvas.rawColor,bg.element.graphic,color);
            before.x=item.x;before.y=item.y;before.width=item.width;before.height=item.height;before.color=color;
            text.element.say(item.label);
        }
        verify(!field::unity.failed,"Cannot draw game overlay");
        field::visible(canvas.root,true);
    }
};

// These references all belong to a single character. A scene change drops
// the handles after restoring only the parts changed by this program.
struct Wardrobe {
    struct Change {
        P renderer=nullptr, mesh=nullptr, materials=nullptr;
        P other=nullptr;
        bool visible=false, otherVisible=false;
        P replacement=nullptr, replacements=nullptr;
    };
    field::World pins;
    std::vector<Change> changes;
    bool applied=false;
};

struct Actor {
    U u{};
    P state=nullptr,valid=nullptr,current=nullptr,scene=nullptr,event=nullptr,autoPlay=nullptr;
    P init=nullptr,accessor=nullptr,root=nullptr,id=nullptr,position=nullptr,input=nullptr;
    P rejected=nullptr,level=nullptr,capacity=nullptr,direction=nullptr,move=nullptr,stop=nullptr;
    P replace=nullptr,reset=nullptr,once=nullptr,stopSlot=nullptr,inSlot=nullptr;
    P resources=nullptr,clipType=nullptr,rendererType=nullptr,getMesh=nullptr,setMesh=nullptr;
    P materials=nullptr,setMaterials=nullptr;
    using Bones=P(*)(P);
    Bones bones=nullptr;
    P controller=nullptr,model=nullptr;
    field::World refs;
    std::map<std::string,P> clips,donors,renderers;
    bool indexed=false;
    Wardrobe wardrobe;
    bool moving=false;
    unsigned animation=0,costume=0,unavailable=0,sceneId=0;
    std::string stateName;
    bool bind(const ReincompSceneHost &h) {
        if(!u.init(h.api,h.log))return false;
        auto ks=u.klass("Dark","KernelState"), kg=u.klass("Dark","KernelGameplay");
        auto sa=u.klass("Dark.Variable","StateActor");
        auto ac=u.klass("Dark.Animation.Actor","ActorController");
        auto aa=u.klass("Dark.Animation.Actor","ActorAccessor");
        auto ai=u.klass("Dark.Animation.Actor.State","ActorStateInput");
        state=u.method(ks,"get_StateActor");current=u.method(sa,"get_CurrentUserActorController");
        valid=u.method(sa,"get_IsValidCurrentUserActor");
        scene=u.method(u.klass("Dark.Kernel","Story"),"get_CurrentSceneId");
        event=u.method(kg,"get_IsInPlayEvent");autoPlay=u.method(kg,"IsAutoPlaying");
        init=u.method(ac,"get_IsInitialized");accessor=u.method(ac,"get_Accessor");
        root=u.method(aa,"get_ModelRoot");id=u.method(ac,"get_Id");
        input=u.method(ac,"get_Input");position=u.method(ac,"get_Position");
        rejected=u.method(ai,"get_IsRejectingInputDirection");level=u.method(ai,"get_MoveLevel");
        capacity=u.method(ai,"get_MoveLevelCapacity");direction=u.method(ai,"get_Direction");
        if(u.failed)return false;
        // Probe optional methods separately. A stripped renderer API must
        // never prevent controls or movement from working.
        auto method=[&](P c,const char *name,int args=0)->P {
            return c?u.class_get_method_from_name(c,name,args):nullptr;
        };
        move=method(ac,"Move",2);stop=method(ac,"Stop");
        replace=method(ac,"ReplaceAnimation",2);reset=method(ac,"ResetAnimation",1);
        once=method(ac,"PlayOneShotSlot",3);stopSlot=method(ac,"StopSlot");inSlot=method(ac,"get_IsInSlotting");
        resources=method(u.klass("UnityEngine","Resources"),"FindObjectsOfTypeAll",1);
        clipType=u.klass("UnityEngine","AnimationClip");
        rendererType=u.klass("UnityEngine","SkinnedMeshRenderer");
        getMesh=method(rendererType,"get_sharedMesh");setMesh=method(rendererType,"set_sharedMesh",1);
        auto renderer=u.klass("UnityEngine","Renderer");
        materials=method(renderer,"get_sharedMaterials");setMaterials=method(renderer,"set_sharedMaterials",1);
        bones=reinterpret_cast<Bones>(h.engine("UnityEngine.SkinnedMeshRenderer::get_bones"));
        u.failed=false;
        return true;
    }
    bool yes(P method,P owner=nullptr){return u.value<bool>(u.call(method,owner));}
    bool observe(Input &sample,P &actor,P &anchor) {
        P actors=u.call(state);
        if(!actors || !yes(valid,actors) || yes(event) || yes(autoPlay))return false;
        actor=u.call(current,actors);
        if(!actor || !yes(init,actor))return false;
        P data=u.call(input,actor),acc=u.call(accessor,actor);
        if(!data || !acc || yes(rejected,data))return false;
        anchor=u.call(root,acc);
        if(!field::alive(anchor)||!field::active(field::object(anchor)))return false;
        auto pos=u.value<V>(u.call(position,actor)), dir=u.value<V>(u.call(direction,data));
        sample.scene=u.value<uint32_t>(u.call(scene));
        sample.x=pos.x;sample.y=pos.y;sample.z=pos.z;
        sample.directionX=dir.x;sample.directionZ=dir.z;
        sample.level=std::clamp(u.value<int>(u.call(level,data)),0,3);
        sample.maxLevel=std::clamp(u.value<int>(u.call(capacity,data)),0,3);
        P name=u.call(id,actor);
        if(name) {
            int n=U::read<int>(name,16);
            if(n>0 && n<64)for(int i=0;i<n;i++) {
                auto ch=U::read<uint16_t>(name,20+2*i);
                sample.actor[i]=ch>=32 && ch<127?char(ch):'?';
            }
        }
        sample.capabilities=Overlay;
        if(move && stop && sample.maxLevel)sample.capabilities|=Movement;
        if(resources && clipType && ((once&&stopSlot&&inSlot)||(replace&&reset)))sample.capabilities|=Animation;
        if(rendererType)sample.capabilities|=Costume;
        if(bones && setMesh && getMesh && materials && setMaterials)sample.capabilities|=MeshSwap;
        return !u.failed;
    }
    void attach(P actor,P anchor,unsigned sceneNumber) {
        controller=refs.keep(actor);model=refs.keep(anchor);sceneId=sceneNumber;
    }
    static P element(P array,unsigned i){return U::read<P>(array,32+i*sizeof(P));}
    static unsigned length(P array){return array?U::read<unsigned>(array,24):0;}
    // Resolve only loaded assets, on selection changes. Never load a path
    // supplied by a guest. Name collisions fail closed.
    P loaded(P type,const std::string &name,bool mesh) {
        if(!resources || !type || (mesh && !getMesh))return nullptr;
        // Only manifest entries can reach this cache. Cache misses too so
        // a guest alternating invalid slots cannot repeatedly scan the scene.
        auto [it,fresh]=(mesh?donors:clips).emplace(name,nullptr);
        if(!fresh)return field::alive(it->second)?it->second:nullptr;
        auto all=u.call(resources,nullptr,{u.type(type)});
        P match=nullptr;
        if(length(all)>65536)return nullptr;
        for(unsigned i=0;i<length(all);i++) {
            P entry=element(all,i);
            if(!field::alive(entry))continue;
            P asset=mesh?u.call(getMesh,entry):entry;
            if(!field::alive(asset)||field::nodeName(asset)!=name)continue;
            if(match)return nullptr;
            match=entry;
        }
        return it->second=match?refs.keep(match):nullptr;
    }
    void undoClip() {
        if(animation && field::alive(model)) {
            if(!stateName.empty())u.call(reset,controller,{u.string_new(stateName.c_str())});
            else if(yes(inSlot,controller))u.call(stopSlot,controller);
        }
        stateName.clear();animation=0;
    }
    bool play(unsigned index,const Package &pack) {
        undoClip();
        if(!index)return true;
        const auto &spec=pack.clips.at(index-1);
        if(spec.state.empty()?(!once||!stopSlot||!inSlot||yes(inSlot,controller)):(!replace||!reset))return false;
        P clip=loaded(clipType,spec.name,false);
        if(!clip)return false;
        stateName=spec.state;animation=index;
        if(stateName.empty()) {
            float blend=.12f,offset=0;
            u.call(once,controller,{clip,&blend,&offset});
        } else u.call(replace,controller,{u.string_new(stateName.c_str()),clip});
        return !u.failed;
    }
    bool sameRig(P a,P b) {
        if(!bones)return false;
        P x=bones(a),y=bones(b);
        if(!length(x)||length(x)>512||length(x)!=length(y))return false;
        for(unsigned i=0;i<length(x);++i) {
            auto l=element(x,i),r=element(y,i);
            if(!field::alive(l)||!field::alive(r)||field::nodeName(l)!=field::nodeName(r))return false;
        }
        return true;
    }
    void undress() {
        if(wardrobe.applied)for(auto &part:wardrobe.changes) {
            if(field::alive(part.renderer)) {
                if(part.other)field::render(part.renderer,part.visible);
                if(part.mesh)u.call(setMesh,part.renderer,{part.mesh});
                if(part.materials)u.call(setMaterials,part.renderer,{part.materials});
            }
            if(field::alive(part.other))field::render(part.other,part.otherVisible);
            u.failed=false;
        }
        wardrobe.pins.close();wardrobe.changes.clear();wardrobe.applied=false;
        costume=0;
    }
    bool indexRenderers() {
        if(indexed)return !renderers.empty();
        indexed=true;
        std::map<std::string,P> found;
        std::vector<P> nodes{model};
        for(size_t i=0;i<nodes.size();i++) {
            P t=nodes[i];
            if(P r=field::component(field::object(t),rendererType)) {
                auto key=field::nodeName(t);
                if(!found.emplace(key,r).second)found[key]=nullptr;
            }
            int count=FIELD_ENGINE("Transform::get_childCount",int(*)(P))(t);
            if(count<0 || nodes.size()+size_t(count)>2048)return false;
            for(int j=0;j<count;j++) {
                P child=FIELD_ENGINE("Transform::GetChild",P(*)(P,int))(t,j);
                if(field::alive(child))nodes.push_back(child);
            }
        }
        for(auto &[key,r]:found)if(r)renderers.emplace(key,refs.keep(r));
        return !renderers.empty();
    }
    bool dress(unsigned index,const Package &pack) {
        undress();
        if(!index)return true;
        if(!rendererType || !indexRenderers())return false;
        auto &pins=wardrobe.pins;
        for(auto &change:pack.costumes.at(index-1)) {
            P r=renderers[change.source];
            if(!field::alive(r))return false;
            auto &part=wardrobe.changes.emplace_back();
            part.renderer=pins.keep(r);
            if(change.mode==0) {
                P other=renderers[change.target];
                if(!field::alive(other)||!field::active(field::object(other)))return false;
                part.other=pins.keep(other);
                part.visible=field::enabled(r);part.otherVisible=field::enabled(other);
            } else {
                if(!getMesh||!materials||!setMaterials)return false;
                P donor=loaded(rendererType,change.target,true);
                if(!donor || donor==r)return false;
                P original=u.call(materials,r), alternate=u.call(materials,donor);
                if(!length(original)||length(original)!=length(alternate))return false;
                part.materials=pins.keep(original);part.replacements=pins.keep(alternate);
                if(change.mode==2) {
                    if(!setMesh || !sameRig(r,donor))return false;
                    part.mesh=pins.keep(u.call(getMesh,r));
                    part.replacement=pins.keep(u.call(getMesh,donor));
                }
            }
        }
        // Preflight every part before modifying any live renderer.
        if(u.failed)return false;
        wardrobe.applied=true;
        for(auto &part:wardrobe.changes) {
            if(part.other) {field::render(part.renderer,false);field::render(part.other,true);}
            if(part.replacement)u.call(setMesh,part.renderer,{part.replacement});
            if(part.replacements)u.call(setMaterials,part.renderer,{part.replacements});
            verify(!u.failed,"Costume rejected by player");
        }
        costume=index;
        return true;
    }
    void apply(const Output &out,const Output &before,const Input &sample,const Package &pack) {
        if(animation && stateName.empty() && !yes(inSlot,controller))animation=0;
        if(out.animation!=before.animation) {
            unavailable&=~Animation;
            if(!play(out.animation,pack))unavailable|=Animation;
        }
        if(out.costume!=before.costume) {
            unavailable&=~Costume;
            if(!dress(out.costume,pack)){undress();unavailable|=Costume;}
        }
        if(out.drive==Drive::Move && (sample.capabilities&Movement)) {
            V directionVector{};
            int amount=0;
            movement(out,sample.maxLevel,directionVector.x,directionVector.z,amount);
            moving=true;
            u.call(move,controller,{&directionVector,&amount});
        } else {
            if(stop && (out.drive==Drive::Stop || moving))u.call(stop,controller);
            moving=false;
        }
        verify(!u.failed,"Field actor rejected a game hook command");
    }
    void clear() {
        u.failed=false;
        if(moving && field::alive(model))u.call(stop,controller);
        moving=false;u.failed=false;
        undoClip();u.failed=false;
        undress();
        clips.clear();donors.clear();renderers.clear();indexed=false;
        refs.close();controller=model=nullptr;sceneId=unavailable=0;
    }
};
} // namespace reincomp::game
