// Keep the arena's initial forward direction. The stock free-run camera
// points at the enemy centroid and spins when the player runs through it.
#pragma once
#include "real_time_view.h"

namespace bunker::battle {
struct CameraRig {
    Unity u{};
    Object output{}, transform{}, forward{}, setForward{}, setPos{}, fov{}, dt{}, ray{};
    size_t distanceOffset = 0;
    bool prepared = false;
    unsigned wave = 0;
    Vec3 heading{}, centre{};
    float distance = 0, tilt = 0;
    bool init(Resolve resolve,Log log) {
        if (prepared) return !u.failed;
        prepared = true;
        if (!u.init(resolve,log)) return false;
        auto tr = u.klass("UnityEngine","Transform");
        output = u.method(u.klass("Cinemachine","CinemachineBrain"),"get_OutputCamera");
        transform = u.method(u.klass("UnityEngine","Component"),"get_transform");
        forward = u.method(tr,"get_forward");
        setForward = u.method(tr,"set_forward",1);
        setPos = u.method(tr,"set_position",1);
        fov = u.method(u.klass("UnityEngine","Camera"),"get_fieldOfView");
        dt = u.method(u.klass("UnityEngine","Time"),"get_unscaledDeltaTime");
        ray = u.method(u.klass("UnityEngine","Physics"),"Raycast",6);
        distanceOffset = u.offset(u.klass("UnityEngine","RaycastHit"),"m_Distance");
        return !u.failed;
    }

    static Vec3 add(Vec3 a,Vec3 b,float factor=1) {
        return {a.x+factor*b.x,a.y+factor*b.y,a.z+factor*b.z};
    }
    static float length(Vec3 p) { return std::sqrt(p.x*p.x+p.y*p.y+p.z*p.z); }
    static bool valid(Vec3 p) {
        return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z);
    }
    // Default-level geometry only. Ignore effects, trigger volumes and
    // moving combatants so an attack cannot push the camera into the floor.
    float clear(Vec3 origin,Vec3 direction,float maximum) {
        alignas(16) uint8_t hit[128]{};
        int mask=1,ignore=1;
        if (!u.value<bool>(u.call(ray,nullptr,{&origin,&direction,hit,&maximum,&mask,&ignore}))) return maximum;
        if (distanceOffset<16 || distanceOffset>sizeof hit+12) return maximum;
        const float at = Unity::read<float>(hit,distanceOffset-16); // unboxed RaycastHit
        return std::clamp(at-.42f,1.f,maximum);
    }
    static Vec3 orbit(Vec3 axis,float pitch) {
        float h=-std::cos(pitch);
        return {h*axis.x,std::sin(pitch),h*axis.z};
    }

    // A near fighter's feet need clearance from the portrait bar. Fit
    // the upper body of the far fighter below the action strip as well.
    float framing(Vec3 actor,float pitch,float tanHalfFov) const {
        const float forward=(actor.x-centre.x)*heading.x+(actor.z-centre.z)*heading.z;
        const float s=std::sin(pitch), c=std::cos(pitch);
        const float foot=actor.y-centre.y, head=foot+2.2f;
        const float low=-(forward*s+foot*c)/(.58f*tanHalfFov) - (forward*c-foot*s);
        const float high=(forward*s+head*c)/(.64f*tanHalfFov) - (forward*c-head*s);
        return std::max(low,high);
    }

    bool late(Object brain,const Display &d,const View &view) {
        if (!brain || !d.player || !view.prepared || view.u.failed || u.failed) return false;
        auto cam = u.call(output,brain);
        if (!cam || cam!=u.call(view.main)) return false;
        auto map = u.call(view.actorMap);
        if (!map) return false;
        auto actor = [&](Id id) -> Object {
            auto a = id ? u.call(view.lookup,map,{&id}) : nullptr;
            return a ? u.call(view.controller,nullptr,{a}) : nullptr;
        };
        auto player = actor(d.player);
        auto goal = actor(d.target);
        if (!player) return false;
        Vec3 me = u.value<Vec3>(u.call(view.actorPos,player));
        Vec3 target = goal ? u.value<Vec3>(u.call(view.actorPos,goal)) : me;
        Object root = u.call(transform,cam);
        if (!root || !valid(me) || !valid(target)) return false;
        Vec3 delta = add(target,me,-1);
        const float spacing = length(delta);
        const bool start = !wave || wave!=d.wave;
        if (start) {
            auto axis = u.value<Vec3>(u.call(forward,root));
            axis.y=0;
            if (length(axis)<.2f || !valid(axis)) return false;
            heading=add({},axis,1.f/length(axis));
            wave=d.wave;
            if (u.report) u.report("Real-time battles: arena camera active");
        }
        const float seconds=std::clamp(u.value<float>(u.call(dt)),.001f,.08f);
        const float track=start ? 1.f : 1.f-std::exp(-seconds*10.f);
        // Bias the frame towards the player and never lose them when the
        // selected target dashes away or a new enemy enters the field.
        float ahead=delta.x*heading.x+delta.z*heading.z;
        float weight=std::clamp(.43f-ahead*.017f,.30f,.54f);
        Vec3 aim=add(me,delta,weight);
        aim.y=me.y+.73f;
        centre=add(centre,add(aim,centre,-1),track);
        if (length(add(me,centre,-1))>5.f) centre=aim;
        float degrees=u.value<float>(u.call(fov,cam));
        float zoom=std::clamp(44.f/std::clamp(degrees,30.f,78.f),.80f,1.24f);
        const float tangent=std::tan(std::clamp(degrees,30.f,78.f)*.0087266463f);
        float desired=.55f+std::clamp(-ahead*.042f,0.f,.18f);
        float range=std::clamp(std::max({(7.9f+spacing*.31f)*zoom,
            framing(me,desired,tangent),framing(target,desired,tangent)}),7.5f,14.8f);
        for (int i=0;i<4;++i) {
            if (clear(centre,orbit(heading,desired),range)>.88f*range) break;
            desired=std::min(1.32f,desired+.19f);
        }
        tilt=start ? desired : tilt+(desired-tilt)*(1-std::exp(-seconds*(desired>tilt?14.f:4.f)));
        auto direction=orbit(heading,tilt);
        float room=clear(centre,direction,range);
        if (room<.56f*range && desired>tilt) {
            // Rise above a pillar without first clipping through a fighter.
            tilt=desired;
            direction=orbit(heading,tilt);
            room=clear(centre,direction,range);
        }
        distance=start ? room : std::min(room,distance+(room-distance)*(1-std::exp(-seconds*6.f)));
        if (!std::isfinite(distance) || !valid(direction) || u.failed) return false;
        u.set(setPos,root,add(centre,direction,distance));
        u.set(setForward,root,add({},direction,-1.f));
        return !u.failed;
    }
};
} // namespace bunker::battle
