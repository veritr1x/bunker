#pragma once
#include "asset.h"

namespace reincomp::field {
struct Scenery {
    struct Node {P go=nullptr,t=nullptr;bool shown=true;};
    std::string name;
    std::map<std::string,Node> nodes;
    void open(Library &lib,const Output &spec) {
        name=spec.world.bytes;
        auto b=assets.get(name,Environment);
        auto count=b.number(512,1);
        for(unsigned i=0;i<count;i++) {
            auto look=b;
            auto key=look.text();
            auto &node=nodes[key];
            if(!node.go) {
                node.go=lib.world.node(key.c_str());
                node.t=lib.world.keep(tr(node.go));
            }
            lib.part(b,node.t,nullptr,nullptr,nullptr,spec.emphasis);
        }
        verify(!b.n);
    }
    void apply(const Output &o) {
        verify(name==o.world.bytes);
        for(unsigned i=0;i<o.partCount;i++) {
            const auto &part=o.parts[i];
            auto &node=nodes.at(part.name.bytes);
            local(node.t,part.transform.offset,part.transform.rotation);
            if(node.shown!=bool(part.shown)) {
                visible(node.go,part.shown);
                node.shown=part.shown;
            }
        }
    }
};

// Pose calculation, blending and IK live in the external program. Unity
// receives only validated local joint transforms for the selected model.
struct ModelView {
    std::string name;
    P go=nullptr,t=nullptr,shade=nullptr;
    Projection projection;
    bool shown=true;
    std::vector<int> parents;
#ifdef REINCOMP_HANDHELD_SCENE
    SkinStreams streams;
    std::vector<Joint> global;
#else
    std::vector<P> joints;
#endif
    void open(Library &lib,const Actor &spec) {
        name=spec.model.bytes;
        auto &w=lib.world;
        auto &asset=assets.content.at(name);
        Block b=assets.get(name,Rig);
        go=w.node(name.c_str());t=w.keep(tr(go));
        auto count=b.number(maxJoints,1),pieces=b.number(256,1);
        verify(count==spec.count);
        b.number(64);
        for(unsigned i=0;i<count;i++) {
            b.get<int>();
            int parent=b.get<int>();
            parents.push_back(parent);
#ifndef REINCOMP_HANDHELD_SCENE
            auto bone=w.node("Joint",parent<0?t:joints.at(parent));
            joints.push_back(w.keep(tr(bone)));
#endif
        }
#ifdef REINCOMP_HANDHELD_SCENE
        global.resize(count);
        b.read(streams.palette.inverse,count);
        streams.palette.pose.resize(count);
        auto boneArray=&streams;
        P bind=nullptr;
#else
        auto boneArray=w.keep(array(klass("Transform"),count,joints.data(),count*sizeof(P)));
        auto matrices=b.take(count*16*sizeof(float));
        auto bind=w.keep(array(klass("Matrix4x4"),count,matrices.p,matrices.n));
#endif
        b=asset.data;
        b.take(asset.header);
        lib.stripe=spec.scan.bytes;
        for(unsigned i=0;i<pieces;i++)
            lib.part(b,t,boneArray,bind,lib.stripe.empty()?nullptr:&projection,1,count);
        verify(!b.n);
        if(spec.shadow.bytes[0]) {
            Geometry g;
            g.quad({-1,0,-.65f},{1,0,-.65f},{1,0,.65f},{-1,0,.65f},{1,1,1,.76f});
            shade=w.build("Contact",g,lib.paint(spec.shadow.bytes,Library::Pass::Glass)).t;
        }
    }
    void apply(const Actor &a) {
        verify(name==a.model.bytes && parents.size()==a.count);
        if(shown!=bool(a.shown)) {
            visible(go,a.shown);
            if(shade)visible(object(shade),a.shown);
            shown=a.shown;
        }
        if(!shown)return;
        if(shade)place(shade,a.contact.offset,a.contact.rotation);
        place(t,a.root.offset,a.root.rotation);
        projection.apply(a);
#ifdef REINCOMP_HANDHELD_SCENE
        // The handheld player retains dynamic vertex uploads, but strips the
        // runtime bone setters. Use the same final palette for both passes.
        for(unsigned j=0;j<a.count;++j) {
            auto &joint=global[j];
            joint=a.joints[j];
            if(parents[j]>=0) {
                auto &p=global[parents[j]];
                joint={p.offset+p.rotation.rotate(joint.offset),p.rotation*joint.rotation};
            }
            verify(point(joint.offset) && pose(joint));
            streams.palette.update(j,joint.offset,joint.rotation);
        }
        streams.upload();
#else
        for(unsigned j=0;j<a.count;++j)local(joints[j],a.joints[j].offset,a.joints[j].rotation);
#endif
    }
};
struct Scene {
    Scenery scenery;
    std::vector<ModelView> models;
    void open(World &world,const Output &o) {
        Library lib(world);
        scenery.open(lib,o);
        models.resize(o.actorCount);
        for(unsigned i=0;i<o.actorCount;i++)models[i].open(lib,o.actors[i]);
    }
    void apply(const Output &o) {
        scenery.apply(o);
        verify(models.size()==o.actorCount);
        for(unsigned i=0;i<o.actorCount;i++)models[i].apply(o.actors[i]);
    }
};
} // namespace reincomp::field
