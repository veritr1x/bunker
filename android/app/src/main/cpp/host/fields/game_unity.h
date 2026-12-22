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
using field::V2;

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
    // Only for packs with images: one RawImage per widget, between its
    // background and its label, and textures decoded once per attachment.
    std::vector<field::CanvasView::Element> pictures;
    std::vector<P> shown;
    std::map<unsigned,P> textures;
    unsigned unavailable=0; // Image while a shown widget's image cannot be drawn
    void clear() {
        if(world.root || !world.handles.empty())world.close();
        canvas={};count=0;
        pictures.clear();shown.clear();textures.clear();unavailable=0;
    }
    // A failure leaves the widget with its colour and label.
    P texture(unsigned index,const Package &pack) {
        auto [it,fresh]=textures.emplace(index,nullptr);
        if(!fresh)return it->second;
        try {
            auto &png=pack.images.at(index-1);
            it->second=field::loadImage(world,{png.data(),png.size()},true);
        } catch(const std::exception &) {it->second=nullptr;}
        if(field::unity.failed)it->second=nullptr;
        field::unity.failed=false;
        return it->second;
    }
    field::CanvasView::Element picture(P owner) {
        field::CanvasView::Element e;
        e.go=world.node("Picture",owner);
        e.t=world.keep(field::add(e.go,field::klass("RectTransform")));
        e.graphic=world.keep(field::add(e.go,field::klass("RawImage","UnityEngine.UI")));
        field::unity.set(canvas.raycast,e.graphic,false);
        e.show(false);
        return e;
    }
    void show(const Output &out,float factor,const Package &pack,bool images) {
        unavailable=0;
        if(!out.count){field::visible(canvas.root,false);return;}
        if(!field::alive(canvas.root)) {
            clear();
            world.open(false);
            canvas.makeCanvas(world,220);
        }
        // Grow a bounded pool so blinking or conditional UI doesn't create
        // and destroy a Unity canvas on every frame.
        images=images && !pack.images.empty();
        while(count<out.count) {
            auto bg=canvas.box(world,canvas.rect,0,0,100,52);
            if(images) {
                pictures.push_back(picture(bg.t));
                shown.push_back(nullptr);
            }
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
                if(i<pictures.size())pictures[i].dims(item.width,item.height);
            }
            if(i<pictures.size()) {
                P art=item.image?texture(item.image,pack):nullptr;
                if(item.image && !art)unavailable|=Image;
                if(art && art!=shown[i]) {
                    static P set=field::unity.method(field::klass("RawImage","UnityEngine.UI"),"set_texture",1);
                    field::unity.call(set,pictures[i].graphic,{art});
                    if(field::unity.failed){field::unity.failed=false;art=nullptr;unavailable|=Image;}
                }
                shown[i]=art;
                pictures[i].show(art!=nullptr);
            } else if(item.image)unavailable|=Image;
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

// The game's own field HUD elements (game.h HudElement), each a GameObject
// field of a HUD component, found by name like the actor's methods. One
// GameObject holds one CanvasGroup, and the game animates its own, so where
// an element already has one, the host works on its direct children instead.
// A hidden part gets a CanvasGroup of the host's at alpha 0 that also lets
// touches through, destroyed to show it again. A moved part keeps the game's
// position as its base: when the game places it again, that becomes the new
// base, and on restore the host only writes the base back.
struct Layout {
    struct Source {const char *space,*name,*field;};
    static constexpr Source sources[hudElements]={
        {"Dark.View.HeadUpDisplay.Menu","MomMenuButtonAction","_momMenuButtonRootObject"},
        {"Dark.Conductor.View.HeadUpDisplay.Access","AccessButtonPlayer","_accessButton"}};
    struct Box {float x,y,width,height;};
    struct Part {
        P go=nullptr,t=nullptr,group=nullptr;
        V2 base{},written{};
        bool moved=false;
    };
    struct Element {
        std::vector<P> owners;
        std::vector<Part> parts;
        P canvas=nullptr; // the root canvas transform, for screen fractions
        unsigned wait=0;
    };
    P types[hudElements]{};
    size_t fields[hudElements]{};
    P groupType=nullptr,canvasType=nullptr,inParent=nullptr,rootCanvas=nullptr,transform=nullptr;
    P rect=nullptr,getAnchored=nullptr,setAnchored=nullptr,setAlpha=nullptr,setBlocks=nullptr;
    bool ready=false;
    field::World pins;
    std::array<Element,hudElements> elements;

    // Optional: a player without these leaves the HUD to the game.
    bool bind(U &u) {
        auto method=[&](P c,const char *name,int args=0)->P {
            return c?u.class_get_method_from_name(c,name,args):nullptr;
        };
        ready=true;
        for(unsigned i=0;i<hudElements;i++) {
            types[i]=u.klass(sources[i].space,sources[i].name);
            fields[i]=types[i]?u.offset(types[i],sources[i].field):0;
            ready=ready && fields[i];
        }
        groupType=u.klass("UnityEngine","CanvasGroup");canvasType=u.klass("UnityEngine","Canvas");
        auto rt=u.klass("UnityEngine","RectTransform"),component=u.klass("UnityEngine","Component");
        inParent=method(component,"GetComponentInParent",1);transform=method(component,"get_transform");
        rootCanvas=method(canvasType,"get_rootCanvas");
        rect=method(rt,"get_rect");getAnchored=method(rt,"get_anchoredPosition");
        setAnchored=method(rt,"set_anchoredPosition",1);
        setAlpha=method(groupType,"set_alpha",1);setBlocks=method(groupType,"set_blocksRaycasts",1);
        ready=ready && !u.failed && inParent && transform && rootCanvas && rect && getAnchored &&
              setAnchored && setAlpha && setBlocks;
        u.failed=false;
        return ready;
    }
    P group(P go) {
        P g=field::component(go,groupType);
        return field::alive(g)?g:nullptr;
    }
    void scan(unsigned i) {
        auto &u=field::unity;
        auto &e=elements[i];
        for(P owner:field::instances(types[i])) {
            P go=field::alive(owner)?U::read<P>(owner,fields[i]):nullptr;
            if(!field::alive(go) || std::find(e.owners.begin(),e.owners.end(),go)!=e.owners.end())continue;
            e.owners.push_back(pins.keep(go));
            P t=field::tr(go);
            if(!e.canvas) {
                P c=u.call(inParent,t,{u.type(canvasType)});
                P root=c?u.call(rootCanvas,c):nullptr, ct=root?u.call(transform,root):nullptr;
                if(field::alive(ct))e.canvas=pins.keep(ct);
            }
            if(!group(go)) {e.parts.push_back({go,pins.keep(t)});continue;}
            int count=FIELD_ENGINE("Transform::get_childCount",int(*)(P))(t);
            for(int j=0;j<count && j<32;j++) {
                P child=FIELD_ENGINE("Transform::GetChild",P(*)(P,int))(t,j);
                P part=field::alive(child)?field::object(child):nullptr;
                if(field::alive(part) && !group(part))e.parts.push_back({pins.keep(part),pins.keep(child)});
            }
        }
        u.failed=false;
    }
    // d is in the root canvas's units. A zero d puts the base back.
    void place(Part &p,V2 d) {
        auto &u=field::unity;
        bool back=!d.x && !d.y;
        if(back && !p.moved)return;
        auto now=u.value<V2>(u.call(getAnchored,p.t));
        if(!p.moved || now.x!=p.written.x || now.y!=p.written.y)p.base=now;
        V2 next=back?p.base:V2{p.base.x+d.x,p.base.y+d.y};
        if(next.x!=now.x || next.y!=now.y)u.call(setAnchored,p.t,{&next});
        p.written=next;p.moved=!back;
    }
    void show(Part &p) {
        if(field::alive(p.t))place(p,{});
        p.moved=false;
        if(p.group)field::destroy(p.group);
        p.group=nullptr;
    }
    void apply(const Output &out) {
        if(!ready)return;
        auto &u=field::unity;
        for(unsigned i=0;i<hudElements;i++) {
            auto &want=out.hud[i];auto &e=elements[i];
            if(want.placement==Placement::Stock) {for(auto &p:e.parts)show(p);continue;}
            e.parts.erase(std::remove_if(e.parts.begin(),e.parts.end(),[](const Part &p){
                return !field::alive(p.t);}),e.parts.end());
            if(e.parts.empty()) {
                // The game builds its HUD after the field. Look again later.
                if(e.wait){--e.wait;continue;}
                e.owners.clear();e.canvas=nullptr;
                scan(i);
                if(e.parts.empty()){e.wait=30;continue;}
            }
            bool hide=want.placement==Placement::Hide;
            V2 d{};
            if(!hide && field::alive(e.canvas)) {
                auto size=u.value<Box>(u.call(rect,e.canvas));
                d={want.x*size.width,want.y*size.height};
            }
            for(auto &p:e.parts) {
                if(hide && !p.group) {
                    if(P g=field::add(p.go,groupType)) {
                        p.group=pins.keep(g);
                        float clear=0;bool through=false;
                        u.call(setAlpha,g,{&clear});u.call(setBlocks,g,{&through});
                    }
                } else if(!hide && p.group) {field::destroy(p.group);p.group=nullptr;}
                place(p,hide?V2{}:d);
            }
            u.failed=false;
        }
    }
    void clear() {
        for(auto &e:elements)for(auto &p:e.parts)show(p);
        field::unity.failed=false;
        pins.close();
        elements={};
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

// Clips from the pack's own bundle. The host loads the bundle from the
// installed package's bytes, as field materials are loaded, and keeps it
// loaded while that package is installed. A map load can unload the bundle or
// its clips; both are loaded again when next needed. Unload(true) frees them.
struct PackClips {
    field::World pins;
    P bundle=nullptr;
    std::map<unsigned,P> clips;  // one-based index; null caches a miss
    bool broken=false;           // this package's bundle does not load here
};

struct Actor {
    U u{};
    P state=nullptr,valid=nullptr,current=nullptr,scene=nullptr,event=nullptr,autoPlay=nullptr;
    P init=nullptr,accessor=nullptr,root=nullptr,id=nullptr,position=nullptr,input=nullptr;
    P rejected=nullptr,level=nullptr,capacity=nullptr,direction=nullptr,move=nullptr,stop=nullptr;
    P replace=nullptr,reset=nullptr,once=nullptr,stopSlot=nullptr,inSlot=nullptr;
    P resources=nullptr,clipType=nullptr,rendererType=nullptr,getMesh=nullptr,setMesh=nullptr;
    P materials=nullptr,setMaterials=nullptr,setSpeed=nullptr,resetSpeed=nullptr;
    using Bones=P(*)(P);
    Bones bones=nullptr;
    P controller=nullptr,model=nullptr;
    field::World refs;
    std::map<std::string,P> clips,donors,renderers;
    bool indexed=false;
    Wardrobe wardrobe;
    PackClips own;
    bool moving=false,speeding=false,pictures=false;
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
        setSpeed=method(ac,"SetMoveSpeed",1);resetSpeed=method(ac,"ResetMoveSpeed");
        replace=method(ac,"ReplaceAnimation",2);reset=method(ac,"ResetAnimation",1);
        once=method(ac,"PlayOneShotSlot",3);stopSlot=method(ac,"StopSlot");inSlot=method(ac,"get_IsInSlotting");
        resources=method(u.klass("UnityEngine","Resources"),"FindObjectsOfTypeAll",1);
        clipType=u.klass("UnityEngine","AnimationClip");
        rendererType=u.klass("UnityEngine","SkinnedMeshRenderer");
        getMesh=method(rendererType,"get_sharedMesh");setMesh=method(rendererType,"set_sharedMesh",1);
        auto renderer=u.klass("UnityEngine","Renderer");
        materials=method(renderer,"get_sharedMaterials");setMaterials=method(renderer,"set_sharedMaterials",1);
        bones=reinterpret_cast<Bones>(h.engine("UnityEngine.SkinnedMeshRenderer::get_bones"));
        // Overlay images use the field art loader and the RawImage that every
        // player keeps. Without them a widget shows only its label.
        pictures=method(u.klass("UnityEngine.UI","RawImage"),"set_texture",1) &&
                 h.engine("UnityEngine.Texture2D::Internal_CreateImpl") &&
                 h.engine("UnityEngine.ImageConversion::LoadImage");
        u.failed=false;
        return true;
    }
    bool yes(P method,P owner=nullptr){return u.value<bool>(u.call(method,owner));}
    // Whether the player role may change hands now: a valid player and no
    // event or automatic play. Also reads the scene id.
    bool calm(unsigned &sceneNumber) {
        u.failed=false;
        P actors=u.call(state);
        sceneNumber=u.value<uint32_t>(u.call(scene));
        bool ok=actors && yes(valid,actors) && !yes(event) && !yes(autoPlay) && !u.failed;
        u.failed=false;
        return ok;
    }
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
        if(setSpeed && resetSpeed && (sample.capabilities&Movement))sample.capabilities|=Speed;
        if(pictures)sample.capabilities|=Image;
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
    bool openBundle(const Package &pack) {
        if(field::alive(own.bundle))return true;
        if(own.broken || pack.clipBundle.empty() || !clipType)return false;
        own.pins.close();own.clips.clear();own.bundle=nullptr;
        try {
            P data=field::managed({pack.clipBundle.data(),pack.clipBundle.size()});
#ifdef REINCOMP_HANDHELD_SCENE
            // Phones keep only the asynchronous loader. Reading assetBundle
            // completes the request, as for the field material in asset.h.
            P request=FIELD_ENGINE("AssetBundle::LoadFromMemoryAsync_Internal",P(*)(P,uint32_t))(data,0);
            P bundle=request?FIELD_ENGINE("AssetBundleCreateRequest::get_assetBundle",P(*)(P))(request):nullptr;
#else
            P bundle=FIELD_ENGINE("AssetBundle::LoadFromMemory_Internal",P(*)(P,uint32_t))(data,0);
#endif
            if(field::alive(bundle))own.bundle=own.pins.keep(bundle);
        } catch(const std::exception &) {}
        u.failed=false;
        // A bundle Unity refuses (wrong build target, a loaded bundle of the
        // same name) is not retried until the package changes.
        own.broken=!own.bundle;
        return !own.broken;
    }
    P packClip(unsigned index,const Package &pack) {
        if(!openBundle(pack))return nullptr;
        auto [it,fresh]=own.clips.emplace(index,nullptr);
        if(!fresh && (!it->second || field::alive(it->second)))return it->second;
        P clip=nullptr;
        try {
            clip=FIELD_ENGINE("AssetBundle::LoadAsset_Internal",P(*)(P,P,P))(own.bundle,
                u.string_new(pack.clips.at(index-1).name.c_str()),u.type(clipType));
        } catch(const std::exception &) {}
        return it->second=field::alive(clip)?own.pins.keep(clip):nullptr;
    }
    // The package changed or was removed. Call after clear().
    void forget() {
        if(field::alive(own.bundle)) {
            try {FIELD_ENGINE("AssetBundle::Unload",void(*)(P,uint8_t))(own.bundle,1);}
            catch(const std::exception &) {}
        }
        own.pins.close();own.clips.clear();own.bundle=nullptr;own.broken=false;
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
        P clip=spec.pack?packClip(index,pack):loaded(clipType,spec.name,false);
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
        // The game's Stop clears a set speed, and Move can call Stop, so set it
        // again after Move on every frame that asks. Only while the actor
        // moves: a speed left set slides a stopping actor at full speed.
        if(out.speed>0 && (sample.capabilities&Speed) && out.drive!=Drive::Stop &&
           (out.drive==Drive::Move || sample.level>0)) {
            float speed=out.speed;
            u.call(setSpeed,controller,{&speed});
            speeding=true;
        } else if(speeding) {
            u.call(resetSpeed,controller);
            speeding=false;
        }
        verify(!u.failed,"Field actor rejected a game hook command");
    }
    void clear() {
        u.failed=false;
        if(moving && field::alive(model))u.call(stop,controller);
        moving=false;u.failed=false;
        if(speeding && field::alive(model))u.call(resetSpeed,controller);
        speeding=false;u.failed=false;
        undoClip();u.failed=false;
        undress();
        clips.clear();donors.clear();renderers.clear();indexed=false;
        refs.close();controller=model=nullptr;sceneId=unavailable=0;
    }
};
} // namespace reincomp::game
