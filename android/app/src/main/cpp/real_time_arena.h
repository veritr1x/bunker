// The ordinary NPC field has an optional path. Without one the game's
// TurnBattleRootTransformMover takes both axes relative to the camera.
// Preserve the level's real walls, floor, and all character collisions.
#pragma once
#include "real_time_view.h"

namespace bunker::battle {
struct Arena {
    Unity u{};
    Object find{}, field{}, path{}, freeArea{}, start{}, end{}, colliderOn{}, setCollider{};
    Object partyViews{}, componentTr{}, parent{}, rect{}, scale{}, setScale{}, anchored{}, setAnchored{};
    Object manager{}, list{}, root{}, controller{}, position{}, setPosition{}, actorPos{}, setActorPos{};
    Object ray{}, bounds{}, transformClass{}, ally{};
    size_t anchorOffset{};
    size_t areaOffset{}, distanceOffset{};
    Vec3 centre{};
    float radius = 0;
    struct Start {
        uint32_t anchor = 0, actor = 0;
        Vec3 at{}, home{};
    };
    std::array<Start,3> formation{};
    bool saved = false, cleared = false;
    uint32_t bar = 0;
    Vec3 originalScale{};
    Point originalPos{};
    void (*writeRef)(Object,Object *,Object) = nullptr;
    bool prepared = false;
    unsigned wave = 0;
    struct Lane {
        uint32_t field{}, area{}, edges[2]{};
        bool initial[2]{};
    };
    std::array<Lane,8> lanes{};

    bool init(Resolve resolve, Log log) {
        if (prepared) return !u.failed;
        prepared=true;
        if (!u.init(resolve,log)) return false;
        writeRef = reinterpret_cast<decltype(writeRef)>(resolve("il2cpp_gc_wbarrier_set_field"));
        constexpr auto tb = "Dark.Game.TurnBattle";
        auto locator = u.klass(tb,"FieldLocatorAccessorBattleWithNpc");
        path = u.klass(tb,"MovableFreeAreaPath");
        auto col = u.klass("UnityEngine","Collider");
        manager=u.method(u.klass(tb,"KernelManagerActor"),"GetManager");
        list=u.method(u.klass(tb,"ManagerActor"),"GetParameterActors");
        auto actor=u.klass(tb,"FieldActor"), ctrl=u.klass("Dark.Animation.Actor","ActorController");
        root=u.method(actor,"FieldTurnBattleActorRootPosition",1);
        ally=u.method(u.klass(tb,"CalculatorActor"),"IsMinePartyActor",1);
        controller=u.method(actor,"FieldTurnBattleActorActorController",1);
        actorPos=u.method(ctrl,"get_Position");
        setActorPos=u.method(ctrl,"set_Position",1);
        bounds=u.method(col,"get_bounds");
        ray=u.method(u.klass("UnityEngine","Physics"),"Raycast",6);
        distanceOffset=u.offset(u.klass("UnityEngine","RaycastHit"),"m_Distance");
        field = u.type(locator);
        find = u.method(u.klass("UnityEngine","Object"),"FindObjectsOfType",1);
        freeArea = u.method(locator,"GetMovableFreeArea");
        areaOffset = u.offset(locator,"_movableFreeArea");
        start = u.method(path,"get_StartBoxCollider");
        end = u.method(path,"get_EndBoxCollider");
        colliderOn = u.method(col,"get_enabled");
        setCollider = u.method(col,"set_enabled",1);
        partyViews = u.type(u.klass("Dark.View.HeadUpDisplay","BattleAllyStatusView"));
        componentTr = u.method(u.klass("UnityEngine","Component"),"get_transform");
        auto tr=u.klass("UnityEngine","Transform");
        auto rt=u.klass("UnityEngine","RectTransform");
        transformClass=tr;
        auto formation=u.klass("Dark.Variable.Game.TurnBattle","BattleActorRootPosition");
        anchorOffset=u.offset(formation,"_rootTransform");
        position=u.method(tr,"get_position");
        setPosition=u.method(tr,"set_position",1);
        parent=u.method(tr,"get_parent");
        scale=u.method(tr,"get_localScale");
        setScale=u.method(tr,"set_localScale",1);
        rect=u.method(rt,"get_rect");
        anchored=u.method(rt,"get_anchoredPosition");
        setAnchored=u.method(rt,"set_anchoredPosition",1);
        return !u.failed;
    }

    Object get(uint32_t handle) {
        auto obj = handle ? u.gchandle_get_target(handle) : nullptr;
        return Unity::read<Object>(obj,16) ? obj : nullptr;
    }
    void drop(uint32_t &handle) {
        if (handle) u.gchandle_free(handle);
        handle = 0;
    }
    Object *reference(Object obj) {
        return reinterpret_cast<Object *>(static_cast<uint8_t *>(obj)+areaOffset);
    }
    void restore() {
        if (!wave) return;
        // The stock next-wave intro expects the party on its original
        // side of the arena. Re-form only after the last enemy has fallen,
        // never during pause or a skill cut-in.
        for (auto &start : formation) {
            if (cleared) {
                if (auto tr=get(start.anchor)) u.set(setPosition,tr,start.home);
                if (auto ctrl=get(start.actor)) u.set(setActorPos,ctrl,start.at);
            }
            drop(start.actor);
            drop(start.anchor);
        }
        saved=cleared=false;
        for (auto &lane : lanes) {
            if (auto owner = get(lane.field)) {
                auto ref = reference(owner);
                if (!*ref) writeRef(owner,ref,get(lane.area));
            }
            for (int i=0; i<2; ++i) {
                if (auto edge = get(lane.edges[i])) {
                    Object exception = nullptr;
                    Object args[]{&lane.initial[i]};
                    u.runtime_invoke(setCollider,edge,args,&exception);
                }
                drop(lane.edges[i]);
            }
            drop(lane.field);
            drop(lane.area);
        }
        if (auto owner = get(bar)) {
            Object exception = nullptr;
            Object s[]{&originalScale}, p[]{&originalPos};
            u.runtime_invoke(setScale,owner,s,&exception);
            u.runtime_invoke(setAnchored,owner,p,&exception);
        }
        radius = 0;
        drop(bar);
        wave = 0;
    }

    bool ground(Vec3 &p,float height) {
        if (distanceOffset<16 || distanceOffset>140) return false;
        alignas(16) uint8_t hit[128]{};
        Vec3 origin{p.x,height+2.5f,p.z}, down{0,-1,0};
        float distance=5.f;
        int layer=1, ignoreTriggers=1;
        if (!u.value<bool>(u.call(ray,nullptr,{&origin,&down,hit,&distance,&layer,&ignoreTriggers}))) return false;
        const float y=origin.y-Unity::read<float>(hit,distanceOffset-16);
        if (!std::isfinite(y) || std::abs(y-height)>1.25f) return false;
        p.y=y;
        return true;
    }

    // The floor can extend through open gates, ending in empty space. Use
    // the existing path's two world-space endpoints to centre a wider disk.
    // Only unlock stages where the centre is actually over the level floor.
    bool measure(Object a,Object b) {
        struct Bounds { Vec3 centre,extents; };
        auto p=u.value<Bounds>(u.call(bounds,a)).centre;
        auto q=u.value<Bounds>(u.call(bounds,b)).centre;
        float dx=p.x-q.x, dz=p.z-q.z;
        float span=std::sqrt(dx*dx+dz*dz);
        if (!(span>=3.f && span<=30.f)) return false;
        Vec3 mid{(p.x+q.x)*.5f,(p.y+q.y)*.5f,(p.z+q.z)*.5f};
        if (!ground(mid,mid.y)) return false;
        centre=mid;
        radius=span*.5f+3.f;
        return true;
    }

    bool check(Vec3 &p) {
        float dx=p.x-centre.x, dz=p.z-centre.z;
        float extent=std::sqrt(dx*dx+dz*dz);
        if (!std::isfinite(extent)) return false;
        if (extent<radius-.75f && p.y>=centre.y-.65f) return false;
        Vec3 candidate=p;
        float edge=std::min(radius,extent);
        for (;edge>.1f;edge-=.45f) {
            candidate={centre.x+dx*edge/extent,centre.y,centre.z+dz*edge/extent};
            if (ground(candidate,centre.y)) {
                if (edge==extent && p.y>=candidate.y-.35f) return false;
                if (p.y>=candidate.y-.1f) candidate.y=p.y; // preserve vertical animation
                p=candidate;
                return true;
            }
        }
        p=centre;
        return true;
    }

    void keepOnField() {
        auto map=u.call(manager);
        auto actors=map ? u.call(list,map) : nullptr;
        auto array=Unity::read<Object>(actors,16);
        auto count=Unity::read<int>(actors,24);
        if (count<=0 || count>maxActors || Unity::read<uintptr_t>(array,24)<unsigned(count)) return;
        size_t next=0;
        for (int i=0;i<count;++i) {
            auto actor=Unity::read<Object>(array,32+i*sizeof(Object));
            if (!actor) continue;
            // The formation anchor also drives off-screen allies following
            // a swap. Fix it first so the next update keeps the correction.
            auto data=u.call(root,nullptr,{actor});
            auto anchor=Unity::read<Object>(data,anchorOffset);
            Vec3 home{};
            if (Unity::read<Object>(anchor,16) && u.object_get_class(anchor)==transformClass) {
                auto p=home=u.value<Vec3>(u.call(position,anchor));
                if (check(p)) u.set(setPosition,anchor,p);
            }
            auto ctrl=u.call(controller,nullptr,{actor});
            if (!Unity::read<Object>(ctrl,16)) continue;
            auto p=u.value<Vec3>(u.call(actorPos,ctrl));
            if (!saved && next<formation.size() && u.value<bool>(u.call(ally,nullptr,{actor}))) {
                auto &start=formation[next++];
                start.actor=u.gchandle_new(ctrl,0);
                start.at=p;
                if (Unity::read<Object>(anchor,16) && u.object_get_class(anchor)==transformClass) {
                    start.anchor=u.gchandle_new(anchor,0);
                    start.home=home;
                }
            }
            if (check(p)) u.set(setActorPos,ctrl,p);
        }
        saved=true;
    }

    void setup(unsigned number) {
        restore();
        wave = number;
        if (writeRef && areaOffset) {
            auto locators = u.call(find,nullptr,{field});
            auto count = Unity::read<uintptr_t>(locators,24);
            for (size_t i=0; i<count && i<lanes.size(); ++i) {
                auto owner = Unity::read<Object>(locators,32+i*sizeof(Object));
                auto area = owner ? Unity::read<Object>(owner,areaOffset) : nullptr;
                if (!area) continue;
                auto route = u.call(freeArea,owner);
                if (!route || u.object_get_class(route)!=path) continue;
                Object edges[]{u.call(start,route),u.call(end,route)};
                if (!edges[0] || !edges[1]) continue; // a different wave, still being set up
                if (!measure(edges[0],edges[1])) continue;
                auto &lane = lanes[i];
                lane.field = u.gchandle_new(owner,0);
                lane.area = u.gchandle_new(area,0);
                for (int j=0; j<2; ++j) {
                    lane.initial[j] = u.value<bool>(u.call(colliderOn,edges[j]));
                    lane.edges[j] = u.gchandle_new(edges[j],0);
                }
                if (u.failed || !lane.field || !lane.area || !lane.edges[0] || !lane.edges[1]) continue;
                writeRef(owner,reference(owner),nullptr);
                if (u.report) u.report("Real-time battles: free movement on NPC field");
            }
        }
        // Scale just the shared ally group, keeping all portraits, HP,
        // touch hitboxes and skill callbacks in the same hierarchy.
        auto views=u.call(find,nullptr,{partyViews});
        auto count=Unity::read<uintptr_t>(views,24);
        if (!count || count>3) return;
        auto view=Unity::read<Object>(views,32);
        auto child=view ? u.call(componentTr,view) : nullptr;
        auto group=child ? u.call(parent,child) : nullptr;
        if (!group || u.failed) return;
        struct Rect { float x,y,w,h; };
        auto size=u.value<Rect>(u.call(rect,group));
        if (size.w<900 || size.w>1500 || size.h<100 || size.h>270) return;
        originalScale=u.value<Vec3>(u.call(scale,group));
        originalPos=u.value<Point>(u.call(anchored,group));
        if (!(originalScale.x>.1f && originalScale.y>.1f && originalPos.y>0)) return;
        bar=u.gchandle_new(group,0);
        if (!bar) return;
        const float shrink=.74f;
        u.set(setScale,group,Vec3{originalScale.x*shrink,originalScale.y*shrink,originalScale.z});
        u.set(setAnchored,group,Point{originalPos.x-32,originalPos.y*shrink-10});
    }

    void frame(const Display &state) {
        const auto number=state.wave;
        if (u.failed || !number) { restore(); return; }
        if (wave!=number) setup(number);
        cleared |= state.cleared;
        // A party switch can re-enable the rail's two contact meshes.
        for (const auto &lane : lanes) if (lane.field)
            for (auto h : lane.edges) {
                auto edge=get(h);
                if (edge && u.value<bool>(u.call(colliderOn,edge))) u.set(setCollider,edge,false);
            }
        if (radius>0 && !u.failed) keepOnField();
        if (u.failed) restore();
    }
};
} // namespace bunker::battle
