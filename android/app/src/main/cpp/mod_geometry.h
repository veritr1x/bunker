#pragma once
#include "mod_story_data.h"
#include <algorithm>
#include <cmath>

// Project room meshes at the player's current position into a Unity texture.
namespace reincomp::stories {
struct XYZ {
    float x,y,z;
    XYZ operator+(XYZ b) const { return {x+b.x,y+b.y,z+b.z}; }
    XYZ operator-(XYZ b) const { return {x-b.x,y-b.y,z-b.z}; }
    XYZ operator*(float k) const { return {x*k,y*k,z*k}; }
};
inline XYZ cross(XYZ a,XYZ b) {
    return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};
}
struct UV { float x,y; };
struct Surface {
    int w,h,count,frames;
    std::vector<unsigned char> texels;
    std::vector<XYZ> positions;
    std::vector<UV> uv;
    std::vector<uint32_t> indices;
    std::vector<float> light;
    void illuminate(bool actor) {
        light.resize(positions.size());
        std::vector<XYZ> normals(count);
        for (int frame=0;frame<frames;++frame) {
            auto p=positions.data()+frame*count;
            std::fill(normals.begin(),normals.end(),XYZ{});
            for (size_t i=0;i<indices.size();i+=3) {
                auto a=indices[i],b=indices[i+1],c=indices[i+2];
                auto n=cross(p[b]-p[a],p[c]-p[a]);
                for (auto k:{a,b,c}) normals[k]=normals[k]+n;
            }
            for (int j=0;j<count;++j) {
                auto n=normals[j];
                n=n*(1.f/std::sqrt(n.x*n.x+n.y*n.y+n.z*n.z+1e-16f));
                float key=std::max(0.f,n.y*.66f-n.z*.61f+n.x*.43f);
                float value=actor ? .76f+key*.51f : .64f+key*.72f;
                if (!actor) {
                    float y=std::clamp(p[j].y/3.8f,0.f,1.f);
                    value*=.78f+.38f*y+.25f*std::max(0.f,n.y);
                    value*=1.f/(1.f+.022f*std::max(0.f,p[j].z-3.f));
                }
                light[frame*count+j]=value;
            }
        }
    }
};
struct FieldReader : Reader {
    template<class T> void take(std::vector<T> &out,size_t count) {
        require(count<=(data.size()-pos)/sizeof(T));
        out.resize(count);
        std::memcpy(out.data(),data.data()+pos,sizeof(T)*count);
        pos+=sizeof(T)*count;
    }
    std::vector<Surface> parse(bool actor) {
        require(data.compare(0,4,"R3D2")==0);
        pos=4;
        std::vector<Surface> parts;
        size_t work=0;
        for (int i=word(128,1);i;--i) {
            auto &s=parts.emplace_back();
            s.count=word(262144,3);
            int indices=word(1500000,3);
            s.frames=word(actor?64:1,1);
            int size=word(4194312,9);
            s.w=word(2048,1); s.h=word(2048,1);
            work+=size_t(indices)*s.frames;
            require(indices%3==0 && work<18000000 && size==s.w*s.h+8);
            require(!(s.w&(s.w-1)) && !(s.h&(s.h-1)));
            take(s.texels,size-8);
            take(s.positions,s.count*s.frames);
            take(s.uv,s.count);
            take(s.indices,indices);
            for (auto n:s.indices) require(n<uint32_t(s.count));
            for (auto a:s.positions) require(std::abs(a.x)<10000 && std::abs(a.y)<10000 && std::abs(a.z)<10000);
            for (auto a:s.uv) require(std::abs(a.x)<1000 && std::abs(a.y)<1000);
            s.illuminate(actor);
        }
        require(pos==data.size());
        return parts;
    }
};
inline std::vector<Surface> loadField(const Path &file,bool actor) {
    auto data=bytes(file,96*1024*1024);
    return FieldReader{{data}}.parse(actor);
}

struct Projector {
    struct Vertex { float x,y,q,u,v,l; };
    int width,height;
    std::vector<float> depth;
    std::vector<Vertex> vertices;
    uint32_t *pixels=nullptr;
    float center=0,unit=0;
    static float edge(const Vertex &a,const Vertex &b,float x,float y) {
        return (b.x-a.x)*(y-a.y)-(b.y-a.y)*(x-a.x);
    }
    static uint32_t gray(float x) {
        return 0xff000000u+uint32_t(std::clamp(x,0.f,255.f))*0x10101u;
    }
    void triangle(const Surface &s,Vertex a,Vertex b,Vertex c,bool actor) {
        if (a.q<=0 || b.q<=0 || c.q<=0) return;
        auto area=edge(a,b,c.x,c.y);
        if (std::abs(area)<.025f) return;
        int left=std::max(0,int(std::min({a.x,b.x,c.x})));
        int right=std::min(width-1,int(std::max({a.x,b.x,c.x})));
        int low=std::max(0,int(std::min({a.y,b.y,c.y})));
        int high=std::min(height-1,int(std::max({a.y,b.y,c.y})));
        if (left>right || low>high) return;
        float inv=1.f/area,dx=(b.y-c.y)*inv,dy=(c.y-a.y)*inv;
        for (int y=low;y<=high;++y) {
            float f=edge(b,c,left+.5f,y+.5f)*inv,g=edge(c,a,left+.5f,y+.5f)*inv;
            int j=y*width+left;
            for (int x=left;x<=right;++x,++j,f+=dx,g+=dy) {
                float h=1-f-g;
                if (f<-.00002f || g<-.00002f || h<-.00002f) continue;
                float q=f*a.q+g*b.q+h*c.q;
                if (q<=depth[j]) continue;
                depth[j]=q;
                float d=1/q;
                int u=int((f*a.u+g*b.u+h*c.u)*d)&(s.w-1);
                int v=int((f*a.v+g*b.v+h*c.v)*d)&(s.h-1);
                float tex=s.texels[v*s.w+u],light=(f*a.l+g*b.l+h*c.l)*d;
                float value=actor ? (tex+5)*(.3f+.7f*light) : (tex+9)*light;
                if (!actor) {
                    float side=(x-width*.5f)/width;
                    value*=1.02f-side*side*.48f;
                    // Soft contact under the boots, in world space.
                    float off=center-unit+side*d*1.26f;
                    float above=(y-height*.5f)/height;
                    float z=d-6.8f+above*.7f;
                    float contact=1-off*off*2.4f-z*z*4.f;
                    if (contact>0) value*=1-.68f*contact*contact;
                }
                pixels[j]=gray(value);
            }
        }
    }
    void draw(const std::vector<Surface> &surfaces,bool actor,float phase,int facing) {
        for (auto &s:surfaces) {
            vertices.resize(s.count);
            int n=s.frames-1;
            float t=n && phase>=0 ? 1.f+std::fmod(phase,float(n)) : 0.f;
            int a=int(t),b=a==0?0:a==n?1:a+1;
            float blend=t-a;
            for (int j=0;j<s.count;++j) {
                int i=a*s.count+j,k=b*s.count+j;
                auto p=s.positions[i]*(1-blend)+s.positions[k]*blend;
                if (actor) { p.x=unit+p.x*facing; p.z*=facing; }
                float x=p.x-center,y=p.y-2.24f,z=p.z+6.65f;
                float d=.988f*z-.155f*y;
                if (d<.4f) { vertices[j]={}; continue; }
                float q=1.f/d;
                float l=s.light[i]*(1-blend)+s.light[k]*blend;
                vertices[j]={width*.5f+x*height*1.39f*q,height*(.5f+(.988f*y+.155f*z)*1.39f*q),
                             q,(s.uv[j].x+8)*s.w*q,(s.uv[j].y+8)*s.h*q,l*q};
            }
            for (size_t i=0;i<s.indices.size();i+=3) {
                auto f=s.indices.data()+i;
                triangle(s,vertices[f[0]],vertices[f[1]],vertices[f[2]],actor);
            }
        }
    }
    void render(uint32_t *buffer,int w,int h,const std::vector<Surface> &room,const std::vector<Surface> &actor,
                float x,float follow,int facing,float phase) {
        width=w; height=h; pixels=buffer;
        unit=x; center=follow;
        depth.assign(w*h,0);
        std::fill(pixels,pixels+w*h,gray(13));
        draw(room,false,0,1);
        draw(actor,true,phase,facing);
        pixels=nullptr;
    }
};
} // namespace reincomp::stories
