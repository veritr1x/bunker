#pragma once
#if defined(__ANDROID__) || defined(__APPLE__) || defined(REINCOMP_MOBILE_STORIES)
#define REINCOMP_HANDHELD_SCENE
#endif
#include "archive.h"
#include "../real_time_unity.h"
#include <array>
#include <vector>
#include <string>
#include <stdexcept>
#include <map>
#include <cstring>
#ifdef REINCOMP_HANDHELD_SCENE
#include "skin.h"
#endif

namespace reincomp::field {
using U = bunker::battle::Unity;
using P = void *;
inline U unity{};
inline const ReincompSceneHost *host=nullptr;
template<class T> T resolve(ReincompResolve r,const char *n) {
    auto address=reinterpret_cast<T>(r(n));
    if (!address) throw std::runtime_error(n);
    return address;
}
// Call the player's registered engine functions on the main thread. Cache
// only code pointers. GameObjects, meshes and managed arrays are scene-owned.
#define FIELD_ENGINE(name,type) ([](){static auto fn=resolve<type>(host->engine,"UnityEngine." name); return fn;}())
#define FIELD_API(name,type) ([](){static auto fn=resolve<type>(host->api,"il2cpp_" name); return fn;}())
inline P klass(const char *name,const char *ns="UnityEngine") {
    auto k=unity.klass(ns,name);
    if(!k) throw std::runtime_error(name);
    return k;
}
inline bool alive(P obj) { return obj && U::read<uintptr_t>(obj,16); }
inline P find(const char *path) {return FIELD_ENGINE("GameObject::Find",P(*)(P))(unity.string_new(path));}
inline P object(P component) {return FIELD_ENGINE("Component::get_gameObject",P(*)(P))(component);}
inline P transform(P component) {return FIELD_ENGINE("Component::get_transform",P(*)(P))(component);}
inline P tr(P go) {return FIELD_ENGINE("GameObject::get_transform",P(*)(P))(go);}
inline void visible(P go,bool on) {if(alive(go))FIELD_ENGINE("GameObject::SetActive",void(*)(P,uint8_t))(go,on);}
inline void parent(P child,P anchor) {FIELD_ENGINE("Transform::SetParent",void(*)(P,P,uint8_t))(child,anchor,0);}
inline void place(P t,V v,Q q={}) {FIELD_ENGINE("Transform::SetPositionAndRotation_Injected",void(*)(P,V*,Q*))(t,&v,&q);}
inline void local(P t,V v,Q q={}) {
    FIELD_ENGINE("Transform::set_localPosition_Injected",void(*)(P,V*))(t,&v);
    FIELD_ENGINE("Transform::set_localRotation_Injected",void(*)(P,Q*))(t,&q);
}
inline V position(P t) {V v;FIELD_ENGINE("Transform::get_position_Injected",void(*)(P,V*))(t,&v);return v;}
inline Q rotation(P t) {Q q;FIELD_ENGINE("Transform::get_rotation_Injected",void(*)(P,Q*))(t,&q);return q;}
inline bool active(P go) {return alive(go)&&FIELD_ENGINE("GameObject::get_activeInHierarchy",uint8_t(*)(P))(go);}
inline bool under(P t,P root) {
    if(!root)return false;
    for(;t;t=FIELD_ENGINE("Transform::GetParent",P(*)(P))(t))if(t==root)return true;
    return false;
}
inline bool enabled(P r) {return FIELD_ENGINE("Renderer::get_enabled",uint8_t(*)(P))(r);}
inline void render(P r,bool on) {if(alive(r))FIELD_ENGINE("Renderer::set_enabled",void(*)(P,uint8_t))(r,on);}
inline std::string nodeName(P t) {
    auto str=FIELD_ENGINE("Object::GetName",P(*)(P))(t);
    std::string name;
    if(str)for(int i=0;i<U::read<int>(str,16);i++) {
        auto c=U::read<uint16_t>(str,20+i*2);
        name+=c<128?char(c):'?';
    }
    return name;
}
inline void size(P t,V scale) {FIELD_ENGINE("Transform::set_localScale_Injected",void(*)(P,V*))(t,&scale);}
inline void destroy(P o) {if(alive(o))FIELD_ENGINE("Object::Destroy",void(*)(P,float))(o,0);}
inline P add(P go,P k) {return FIELD_ENGINE("GameObject::Internal_AddComponentWithType",P(*)(P,P))(go,unity.type(k));}
inline P component(P go,P k) {return FIELD_ENGINE("GameObject::GetComponent",P(*)(P,P))(go,unity.type(k));}
inline int prop(const char *n) {return FIELD_ENGINE("Shader::PropertyToID",int(*)(P))(unity.string_new(n));}
inline void tint(P mat,Color c) {
    static int id=prop("_Color");
    FIELD_ENGINE("Material::SetColorImpl_Injected",void(*)(P,int,Color*))(mat,id,&c);
}
inline void value(P mat,const char *key,float v) {FIELD_ENGINE("Material::SetFloatImpl",void(*)(P,int,float))(mat,prop(key),v);}
inline P shader(const char *name) {
    auto s=unity.string_new(name);
    auto p=FIELD_ENGINE("Shader::Find",P(*)(P))(s);
#ifndef REINCOMP_HANDHELD_SCENE
    if (!p) p=FIELD_ENGINE("Shader::FindBuiltin",P(*)(P))(s);
#endif
    if (!p) throw std::runtime_error(name);
    return p;
}
inline P array(P cls,size_t count,const void *data=nullptr,size_t bytes=0) {
    P a=FIELD_API("array_new",P(*)(P,size_t))(cls,count);
    if (!a) throw std::runtime_error("managed array allocation");
    if (data && bytes) std::memcpy(static_cast<uint8_t *>(a)+32,data,bytes);
    return a;
}
inline std::vector<P> instances(P k) {
    P a=FIELD_ENGINE("Object::FindObjectsOfType",P(*)(P))(unity.type(k));
    if (!a) return {};
    auto first=reinterpret_cast<P*>(static_cast<uint8_t*>(a)+32);
    // P is void*. Brace initialization would store the two iterators
    // themselves as objects instead of copying the array elements.
    return std::vector<P>(first,first+U::read<uint32_t>(a,24));
}
struct Geometry {
    std::vector<V> vertices;
    std::vector<V2> uv;
    std::vector<Color> colors;
    std::vector<int> faces;
    void quad(V a,V b,V c,V d,Color color={}) {
        int i=int(vertices.size());
        vertices.insert(vertices.end(),{a,b,c,d});
        colors.insert(colors.end(),4,color);
        uv.insert(uv.end(),{{0,0},{1,0},{1,1},{0,1}});
        faces.insert(faces.end(),{i,i+1,i+2,i+2,i+3,i});
    }
};
struct Influences {
    struct WeightedBone { float weight;int index; };
    std::vector<uint8_t> counts;
    std::vector<WeightedBone> bones;
};
struct Mesh {P mesh=nullptr,go=nullptr,t=nullptr,renderer=nullptr;};

#ifdef REINCOMP_HANDHELD_SCENE
struct SkinStreams {
    struct Surface {
        P mesh,buffer;
        std::vector<V> vertices;
        Influences weights;
    };
    SkinPalette palette;
    std::vector<Surface> surfaces;
    void upload() {
        // One persistent managed buffer per surface, including the echo scan.
        // Keep the original UVs, lighting, topology and depth-only material.
        for(auto &s:surfaces) {
            auto output=reinterpret_cast<V*>(static_cast<uint8_t*>(s.buffer)+32);
            palette.deform(s.vertices,s.weights,output);
            auto count=int(s.vertices.size());
            FIELD_ENGINE("Mesh::SetArrayForChannelImpl",void(*)(P,int,int,int,P,int,int,int))(
                s.mesh,0,0,3,s.buffer,count,0,count);
        }
    }
};
using Skeleton=SkinStreams*;
#else
using Skeleton=P;
#endif

struct World {
    int layer=8;
    P root=nullptr,cam=nullptr,camTransform=nullptr;
    std::vector<P> resources;
    std::vector<uint32_t> handles;
    P keep(P p) {
        if (!p) throw std::runtime_error("failed to create a scene resource");
        handles.push_back(unity.gchandle_new(p,0));
        return p;
    }
    P resource(P p) {resources.push_back(keep(p));return p;}
    P node(const char *name,P parentTransform=nullptr) {
        static P k=klass("GameObject");
        P go=keep(unity.object_new(k));
        FIELD_ENGINE("GameObject::Internal_CreateGameObject",void(*)(P,P))(go,unity.string_new(name));
        if(parentTransform || root)parent(tr(go),parentTransform?parentTransform:tr(root));
        FIELD_ENGINE("GameObject::set_layer",void(*)(P,int))(go,layer);
        return go;
    }
    void open(bool camera) {
        root=node("External field");
        if (!camera)return;
        auto go=node("Field camera");
        cam=keep(add(go,klass("Camera")));
        camTransform=keep(tr(go));
        FIELD_ENGINE("Camera::set_clearFlags",void(*)(P,int))(cam,2);
        Color c{.08f,.11f,.17f,1};
        FIELD_ENGINE("Camera::set_backgroundColor_Injected",void(*)(P,Color*))(cam,&c);
        FIELD_ENGINE("Camera::set_depth",void(*)(P,float))(cam,88);
        FIELD_ENGINE("Camera::set_cullingMask",void(*)(P,int))(cam,1<<layer);
        FIELD_ENGINE("Camera::set_nearClipPlane",void(*)(P,float))(cam,.04f);
        FIELD_ENGINE("Camera::set_farClipPlane",void(*)(P,float))(cam,420.f);
        FIELD_ENGINE("Camera::set_useOcclusionCulling",void(*)(P,uint8_t))(cam,0);
        FIELD_ENGINE("Camera::set_allowHDR",void(*)(P,uint8_t))(cam,0);
    }
    void view(const Shot &s) {
        place(camTransform,s.eye,s.rotation());
        FIELD_ENGINE("Camera::set_fieldOfView",void(*)(P,float))(cam,s.fov);
    }
    P material(P effect,Color color={},int queue=2000) {
        static P k=klass("Material");
        P m=resource(unity.object_new(k));
        FIELD_ENGINE("Material::CreateWithShader",void(*)(P,P))(m,effect);
        FIELD_ENGINE("Material::set_renderQueue",void(*)(P,int))(m,queue);
        tint(m,color);
        return m;
    }
    P solid(Color base={}) {
        P mat=material(shader("Hidden/Internal-Colored"),base);
        value(mat,"_ZWrite",1); value(mat,"_ZTest",4);value(mat,"_Cull",0);
        value(mat,"_SrcBlend",1);value(mat,"_DstBlend",0);
        return mat;
    }
    void channel(P mesh,int attribute,int dims,P data,int count) {
        FIELD_ENGINE("Mesh::SetArrayForChannelImpl",void(*)(P,int,int,int,P,int,int,int))(mesh,attribute,0,dims,data,count,0,count);
    }
    Mesh build(const char *name,const Geometry &g,P mat,P anchor=nullptr,
               Skeleton bones=nullptr,P bind=nullptr,const Influences *weights=nullptr) {
        static P mk=klass("Mesh"),vec=klass("Vector3"),uv=klass("Vector2"),col=klass("Color"),
#ifdef REINCOMP_HANDHELD_SCENE
                 integer=klass("UInt16","System"),filter=klass("MeshFilter"),renderer=klass("MeshRenderer");
#else
                 integer=klass("Int32","System"),filter=klass("MeshFilter"),renderer=klass("MeshRenderer");
#endif
        auto n=g.vertices.size();
        if (!n || !g.faces.size()) throw std::runtime_error("empty geometry");
        P mesh=resource(unity.object_new(mk));
        FIELD_ENGINE("Mesh::Internal_Create",void(*)(P))(mesh);
#ifdef REINCOMP_HANDHELD_SCENE
        (void)bind;
        if(n>=65536)throw std::runtime_error("Mesh exceeds the phone index limit");
        if(bones)FIELD_ENGINE("Mesh::MarkDynamicImpl",void(*)(P))(mesh);
        auto points=array(vec,n,g.vertices.data(),n*sizeof(V));
        if(bones) {
            if(!weights)throw std::runtime_error("Missing skin data");
            bones->palette.check(*weights,n);
            bones->surfaces.push_back({mesh,keep(points),g.vertices,*weights});
        }
        channel(mesh,0,3,points,int(n));
#else
        FIELD_ENGINE("Mesh::set_indexFormat",void(*)(P,int))(mesh,1);
        channel(mesh,0,3,array(vec,n,g.vertices.data(),n*sizeof(V)),int(n));
#endif
        if(g.colors.size()==n) channel(mesh,3,4,array(col,n,g.colors.data(),n*sizeof(Color)),int(n));
        if(g.uv.size()==n) channel(mesh,4,2,array(uv,n,g.uv.data(),n*sizeof(V2)),int(n));
        auto count=g.faces.size();
#ifdef REINCOMP_HANDHELD_SCENE
        std::vector<uint16_t> indices(g.faces.begin(),g.faces.end());
        auto a=array(integer,count,indices.data(),count*sizeof(uint16_t));
        FIELD_ENGINE("Mesh::SetIndicesImpl",void(*)(P,int,int,int,P,int,int,uint8_t,int))(mesh,0,0,0,a,0,int(count),1,0);
        P go=node(name,anchor);
        if(bones) {
            V box[2]={{0,.9f,0},{1.5f,1.6f,1.5f}};
            FIELD_ENGINE("Mesh::set_bounds_Injected",void(*)(P,V*))(mesh,box);
        }
        P r;
        {
#else
        auto a=array(integer,count,g.faces.data(),count*sizeof(int));
        FIELD_ENGINE("Mesh::SetIndicesImpl",void(*)(P,int,int,int,P,int,int,uint8_t,int))(mesh,0,0,1,a,0,int(count),1,0);
        P go=node(name,anchor);
        P r;
        if (bones) {
            static P skin=klass("SkinnedMeshRenderer");
            FIELD_ENGINE("Mesh::set_bindposes",void(*)(P,P))(mesh,bind);
            FIELD_ENGINE("Mesh::InternalSetBoneWeights",void(*)(P,const uint8_t*,int,const void*,int))(
                mesh,weights->counts.data(),int(n),weights->bones.data(),int(weights->bones.size()));
            r=keep(add(go,skin));
            FIELD_ENGINE("SkinnedMeshRenderer::set_sharedMesh",void(*)(P,P))(r,mesh);
            FIELD_ENGINE("SkinnedMeshRenderer::set_bones",void(*)(P,P))(r,bones);
            FIELD_ENGINE("SkinnedMeshRenderer::set_rootBone",void(*)(P,P))(r,anchor);
            FIELD_ENGINE("SkinnedMeshRenderer::set_quality",void(*)(P,int))(r,4);
            FIELD_ENGINE("SkinnedMeshRenderer::set_updateWhenOffscreen",void(*)(P,uint8_t))(r,1);
            V box[2]={{0,.9f,0},{1.5f,1.6f,1.5f}};
            FIELD_ENGINE("SkinnedMeshRenderer::SetLocalAABB_Injected",void(*)(P,V*))(r,box);
        } else {
#endif
            auto mf=add(go,filter);
            FIELD_ENGINE("MeshFilter::set_sharedMesh",void(*)(P,P))(mf,mesh);
            r=keep(add(go,renderer));
        }
        FIELD_ENGINE("Renderer::set_shadowCastingMode",void(*)(P,int))(r,0);
        FIELD_ENGINE("Renderer::SetMaterial",void(*)(P,P))(r,mat);
        return {mesh,go,keep(tr(go)),r};
    }
    void close() {
        if (root) {visible(root,false);destroy(root);}
        for(auto it=resources.rbegin();it!=resources.rend();++it) destroy(*it);
        for(auto h:handles)if(h)unity.gchandle_free(h);
        handles.clear();resources.clear();cam=camTransform=root=nullptr;
    }
};
} // namespace reincomp::field
