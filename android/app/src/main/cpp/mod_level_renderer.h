#pragma once
#include "mod_exploration.h"
#include <limits>

// Orthographic 3D pass for the shared story canvas. Rendering into a private
// texture leaves the live game's transforms, camera, lights and layers alone.
namespace reincomp::stories {
struct Rotation {
    float sx,cx,sy,cy,sz,cz;
    explicit Rotation(Vertex a):sx(std::sin(a.x*radians)),cx(std::cos(a.x*radians)),
        sy(std::sin(a.y*radians)),cy(std::cos(a.y*radians)),sz(std::sin(a.z*radians)),cz(std::cos(a.z*radians)) {}
    Vertex operator()(Vertex a) const {
        float y=a.y*cx-a.z*sx,z=a.y*sx+a.z*cx;
        float x=a.x*cy+z*sy;
        return {x*cz-y*sz,x*sz+y*cz,z*cy-a.x*sy};
    }
};

struct Solid {
    std::vector<Vertex> positions;
    std::vector<std::array<int,3>> faces;
    static Solid box() {
        Solid s;
        for (float y:{-.5f,.5f}) for (float z:{-.5f,.5f}) for (float x:{-.5f,.5f})
            s.positions.push_back({x,y,z});
        for (auto q:std::array<std::array<int,4>,6>{{
                {0,1,3,2},{4,6,7,5},{0,4,5,1},{2,3,7,6},{0,2,6,4},{1,5,7,3}}}) {
            s.faces.push_back({q[0],q[1],q[2]});
            s.faces.push_back({q[0],q[2],q[3]});
        }
        return s;
    }
    static Solid round(Part::Shape shape) {
        Solid s;
        bool orb=shape==Part::Orb,cone=shape==Part::Cone;
        int rings=orb?5:cone?1:2;
        s.positions={{0,-.5f,0},{0,.5f,0}};
        for (int j=0;j<rings;++j) {
            float latitude=(j-2)*30*radians;
            float radius=orb?.5f*std::cos(latitude):.5f;
            float y=orb?.5f*std::sin(latitude):j-.5f;
            for (int i=0;i<12;++i) {
                float a=i*30*radians;
                s.positions.push_back({radius*std::cos(a),y,radius*std::sin(a)});
                int from=2+12*j+i,to=2+12*j+(i+1)%12;
                if (!j) s.faces.push_back({0,from,to});
                if (j==rings-1) s.faces.push_back({1,to,from});
                if (j) {
                    s.faces.push_back({from-12,from,to});
                    s.faces.push_back({from-12,to,to-12});
                }
            }
        }
        return s;
    }
};

struct LevelRenderer {
    struct Image {
        int width=0,height=0;
        std::vector<uint32_t> pixels;
        uint32_t sample(Ground uv) const {
            auto wrap=[](float x,int length) {
                return std::min(length-1,int((x-std::floor(x))*length));
            };
            return pixels[wrap(uv.z,height)*width+wrap(uv.x,width)];
        }
    };
    // Local transforms are rigid. A long arm does not stretch the hand
    // attached to it. Scaling belongs to the geometry, never the joint.
    struct Joint {
        Vertex x,y,z,origin;
        Vertex vector(Vertex p) const { return x*p.x+y*p.y+z*p.z; }
        Vertex point(Vertex p) const { return vector(p)+origin; }
        Joint child(const Rotation &r,Vertex pos,Vertex pivot) const {
            return {vector(r({1,0,0})),vector(r({0,1,0})),vector(r({0,0,1})),
                    point(pos+pivot-r(pivot))};
        }
    };
    static void animate(const Part &part,const Walker &unit,float t,Vertex &pos,Vertex &angles) {
        if (part.frames.empty()) return;
        float clock=part.cycle==Part::Distance?unit.travel:t;
        float u=clock*part.rate;
        u-=std::floor(u);
        auto &keys=part.frames;
        auto it=std::upper_bound(keys.begin(),keys.end(),u,[](float phase,const Part::Key &key) {
            return phase<key.phase;
        });
        auto &a=*(it-1);
        auto &b=it==keys.end()?keys.front():*it;
        float mix=(u-a.phase)/((it==keys.end()?1:b.phase)-a.phase);
        float strength=part.cycle==Part::Distance?unit.stride:part.cycle==Part::Idle?1-unit.stride:1;
        pos=pos+(a.at*(1-mix)+b.at*mix)*strength;
        angles=angles+(a.rotate*(1-mix)+b.rotate*mix)*strength;
    }
    std::vector<Joint> joints;
    std::map<std::string,Image> images;
    template<class Loader>
    void prepare(const Campaign &spec,const Level &level,Loader load) {
        std::set<std::string> names;
        auto find=[&](int model){
            for (auto &part:spec.models[model]) if (!part.texture.empty()) names.insert(part.texture);
        };
        find(level.player);
        for (auto &a:level.actors) find(a.model);
        size_t available=4*1024*1024;
        for (auto p=images.begin();p!=images.end();) {
            if (!names.count(p->first)) p=images.erase(p);
            else { available-=p->second.pixels.size(); ++p; }
        }
        for (auto &name:names) if (!images.count(name)) {
            auto &image=images[name];
            load(name,image,available);
            available-=image.pixels.size();
        }
    }
    struct Face {
        Vertex a,b,c;
        uint32_t color;
        const Image *image=nullptr;
        std::array<Ground,3> uv{};
    };
    int shadowSize=768;
    static constexpr float clearDepth=1e12f;
    std::vector<float> depth,sun;
    std::vector<Vertex> transformed;
    std::vector<Face> geometry;
    int width=0,height=0,budget=0;
    bool clipped=false;
    const Lens *lens=nullptr;
    float density=0;
    // Colors match Unity RGBA32 byte order. The intermediate high byte
    // marks surfaces receiving directional lighting.
    static uint32_t rgb(float r,float g,float b) {
        return uint32_t(std::clamp(r,0.f,255.f)) | uint32_t(std::clamp(g,0.f,255.f))<<8 |
               uint32_t(std::clamp(b,0.f,255.f))<<16;
    }
    static uint32_t mix(uint32_t c,uint32_t other,float t,float light=1) {
        float k=light*(1-t);
        return rgb(k*(c&255)+t*(other&255),k*((c>>8)&255)+t*((other>>8)&255),k*((c>>16)&255)+t*((other>>16)&255));
    }
    void instance(const Campaign &campaign,int key,const Walker &unit,float base,float scale,float t) {
        static const Solid shapes[]={Solid::box(),Solid::round(Part::Cylinder),Solid::round(Part::Cone),Solid::round(Part::Orb)};
        Rotation yaw({0,unit.yaw,0});
        Joint root{yaw({scale,0,0}),yaw({0,scale,0}),yaw({0,0,scale}),{unit.at.x,base,unit.at.z}};
        joints.clear();
        for (auto &part:campaign.models[key]) {
            auto pos=part.at,angles=part.rotate;
            float phase=t*part.rate*360*radians;
            float step=std::sin(unit.travel*part.rate*360*radians)*unit.stride;
            switch (part.motion) {
            case Part::Bob: pos.y+=part.amount*std::sin(phase); break;
            case Part::Spin: angles.y+=std::remainder(t*part.rate*part.amount,360.f); break;
            case Part::Swing: angles.x+=part.amount*step; break;
            case Part::Step:
                pos.z+=part.amount*step;
                pos.y+=std::max(0.f,part.amount*std::cos(unit.travel*part.rate*360*radians)*unit.stride)*.55f;
                break;
            default: break;
            }
            animate(part,unit,t,pos,angles);
            auto &parent=part.parent<0?root:joints[part.parent];
            auto joint=parent.child(Rotation(angles),pos,part.pivot);
            joints.push_back(joint);
            const Image *image=nullptr;
            if (!part.texture.empty()) {
                auto found=images.find(part.texture);
                if (found!=images.end() && !found->second.pixels.empty()) image=&found->second;
            }
            auto &points=part.shape==Part::Mesh?part.vertices:shapes[part.shape].positions;
            auto &faces=part.shape==Part::Mesh?part.faces:shapes[part.shape].faces;
            transformed.clear();
            for (auto p:points) {
                p={p.x*part.size.x,p.y*part.size.y,p.z*part.size.z};
                transformed.push_back(joint.point(p));
            }
            for (auto face:faces) {
                auto a=transformed[face[0]],b=transformed[face[1]],c=transformed[face[2]];
                uint32_t tint=part.color&0xffffff;
                if (part.lit) {
                    auto u=b-a,v=c-a;
                    Vertex n{u.y*v.z-u.z*v.y,u.z*v.x-u.x*v.z,u.x*v.y-u.y*v.x};
                    float mag=std::sqrt(n.x*n.x+n.y*n.y+n.z*n.z);
                    if (mag<1e-8f) continue;
                    float eye=n.y*lens->tilt-(n.z*lens->rightX-n.x*lens->rightZ)*lens->up;
                    n=n*((eye<0?-1.f:1.f)/mag);
                    float keyLight=std::max(0.f,(-.58f*n.x+n.y+.38f*n.z)*.822f);
                    float strength=.68f+.36f*keyLight+.09f*n.y;
                    tint=mix(tint,0,0,strength)|0xff000000;
                }
                geometry.push_back({a,b,c,tint,image});
                if (image) geometry.back().uv={part.uv[face[0]],part.uv[face[1]],part.uv[face[2]]};
            }
        }
    }

    // Walk only covered spans. Clip before integer conversion, including
    // for very large meshes outside the camera's volume.
    template<bool shadow,bool mapped=false>
    void raster(Vertex a,Vertex b,Vertex c,uint32_t *pixels,uint32_t color,const Face *source=nullptr) {
        int w=shadow?shadowSize:width,h=shadow?shadowSize:height;
        if (budget<=0) { clipped=true; return; }
        Ground s,t,u;
        if constexpr (mapped) { s=source->uv[0]; t=source->uv[1]; u=source->uv[2]; }
        if (a.y>b.y) { std::swap(a,b); if constexpr (mapped) std::swap(s,t); }
        if (b.y>c.y) { std::swap(b,c); if constexpr (mapped) std::swap(t,u); }
        if (a.y>b.y) { std::swap(a,b); if constexpr (mapped) std::swap(s,t); }
        if (c.y<0 || a.y>h || c.y-a.y<1e-5f || std::max({a.x,b.x,c.x})<0 || std::min({a.x,b.x,c.x})>w) return;
        auto *z=shadow?sun.data():depth.data();
        Vertex full=(c-a)*(1.f/(c.y-a.y));
        float span=b.x-a.x-(b.y-a.y)*full.x;
        if (std::abs(span)<1e-5f) return;
        float dz=(b.z-a.z-(b.y-a.y)*full.z)/span;
        // Orthographic projection keeps both texture axes affine.
        Ground perY,perX;
        if constexpr (mapped) {
            perY=(u-s)*(1.f/(c.y-a.y));
            perX=(t-s-perY*(b.y-a.y))*(1.f/span);
        }
        auto start=[](float p,int limit){return int(std::ceil(std::clamp(p-.5f,0.f,float(limit))));};
        auto half=[&](Vertex p,Vertex q) {
            int y0=start(p.y,h),y1=start(q.y,h);
            if (y0>=y1) return;
            float dx=(q.x-p.x)/(q.y-p.y);
            for (int y=y0;y<y1 && budget>0;++y) {
                float delta=y+.5f-a.y,base=a.x+full.x*delta,end=p.x+dx*(y+.5f-p.y);
                int left=start(std::min(base,end),w),right=start(std::max(base,end),w);
                budget-=std::max(8,right-left);
                float d=a.z+full.z*delta+dz*(left+.5f-base);
                for (int k=y*w+left;k<y*w+right;++k,d+=dz) if (d<z[k]) {
                    uint32_t shade=color;
                    if constexpr (mapped) {
                        auto uv=s+perY*delta+perX*(k-y*w+.5f-base);
                        auto texel=source->image->sample(uv);
                        if ((texel>>24)<128) continue;
                        if constexpr (!shadow) {
                            auto tinted=[&](int shift) {
                                return ((((texel>>shift)&255)*((color>>shift)&255)+127)/255)<<shift;
                            };
                            shade=(color&0xff000000u)|tinted(0)|tinted(8)|tinted(16);
                        }
                    }
                    z[k]=d;
                    if constexpr (!shadow) pixels[k]=shade;
                }
            }
        };
        half(a,b); half(b,c);
    }
    template<bool shadow>
    void draw(const Face &f,Vertex a,Vertex b,Vertex c,uint32_t *pixels) {
        if (f.image) raster<shadow,true>(a,b,c,pixels,f.color,&f);
        else raster<shadow>(a,b,c,pixels,f.color);
    }
    Vertex light(Vertex p) const {
        return {shadowSize*.5f+density*(p.x-lens->center.x+.58f*p.y),
                shadowSize*.5f+density*(p.z-lens->center.z-.38f*p.y),-p.y};
    }
    float visibility(float x,float y,float z) const {
        // Bilinear filtering softens the outer edge without sampling
        // neighboring geometry at the wrong depth.
        float u=shadowSize*.5f+density*(x+.58f*y)-.5f;
        float v=shadowSize*.5f+density*(z-.38f*y)-.5f;
        if (!(u>=0 && v>=0 && u<shadowSize-1 && v<shadowSize-1)) return 1;
        int a=int(u),b=int(v);
        auto *ptr=sun.data()+a+shadowSize*b;
        float bias=.8f/density;
        auto sample=[&](float d) {return std::clamp((d+y+bias)*5+.95f,.59f,1.f);};
        auto row=[&](auto p){return sample(*p)*(1-u+a)+sample(p[1])*(u-a);};
        return (1-v+b)*row(ptr)+(v-b)*row(ptr+shadowSize);
    }
    void contact(uint32_t *pixels,Ground at,float radius) {
        if (radius<=0) return;
        Vertex p=lens->project({at.x,0,at.z},float(height));
        float rx=radius*height/lens->span,ry=rx*lens->tilt;
        int x0=std::max(0,int(p.x-rx)),x1=std::min(width,int(p.x+rx+1));
        int y0=std::max(0,int(p.y-ry)),y1=std::min(height,int(p.y+ry+1));
        for (int y=y0;y<y1;++y) for (int x=x0;x<x1;++x) {
            int i=y*width+x;
            float dx=(x+.5f-p.x)/rx,dz=(y+.5f-p.y)/ry,amount=1-dx*dx-dz*dz;
            if (amount>0 && std::abs(depth[i]-p.z-dz*radius*lens->up)<.07f)
                pixels[i]=mix(pixels[i],0,0,1-.42f*amount*amount)|0xff000000;
        }
    }
    void render(uint32_t *pixels,int w,int h,const Exploration &state,const Progress &progress) {
        width=w; height=h;
        shadowSize=w<=640?512:768;
        lens=&state.lens;
        auto &l=*state.level;
        auto &spec=*progress.spec;
        geometry.clear();
        clipped=false;
        for (size_t i=0;i<l.actors.size();++i) {
            auto &a=l.actors[i];
            if (progress.allows(a.when)) instance(spec,a.model,state.units[i],a.at.y,a.scale,state.time);
        }
        instance(spec,l.player,state.hero,0,1,state.time);

        density=shadowSize/(lens->span*std::max(2.7f,1.45f/lens->tilt));
        sun.assign(shadowSize*shadowSize,clearDepth);
        budget=shadowSize*shadowSize*16;
        for (auto &f:geometry) if (f.color>>24)
            draw<true>(f,light(f.a),light(f.b),light(f.c),nullptr);

        depth.assign(w*h,clearDepth);
        budget=w*h*24;
        for (auto &f:geometry)
            draw<false>(f,lens->project(f.a,float(h)),lens->project(f.b,float(h)),lens->project(f.c,float(h)),pixels);

        float step=lens->span/h;
        for (int y=0;y<h;++y) {
            uint32_t sky=mix(l.sky,l.fog,std::clamp(1.3f-1.25f*y/h,0.f,1.f))|0xff000000;
            float sy=(y+.5f-h*.5f)*step;
            for (int x=0;x<w;++x) {
                int k=y*w+x;
                float d=depth[k];
                if (d==clearDepth) { pixels[k]=sky; continue; }
                auto relative=lens->direction((x+.5f-w*.5f)*step,sy*lens->tilt+d*lens->up);
                float altitude=sy*lens->up-d*lens->tilt;
                float lit=(pixels[k]>>24)?visibility(relative.x,altitude,relative.z):1;
                float haze=std::clamp((d/lens->span-.13f)*.32f,0.f,.94f);
                pixels[k]=mix(pixels[k],l.fog,haze,lit)|0xff000000;
            }
        }
        contact(pixels,state.hero.at,l.shadow);
        for (size_t i=0;i<l.actors.size();++i)
            if (progress.allows(l.actors[i].when)) contact(pixels,state.units[i].at,l.actors[i].shadow);
    }
};
} // namespace reincomp::stories
