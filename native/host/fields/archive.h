#pragma once
#include "index.h"

namespace reincomp::field {
enum Kind : unsigned { Image=1, Audio, Panned, Environment, Rig, Material };
enum Flags : unsigned { Weighted=1, Glass=2, Cutout=4, Emissive=8, Scan=16 };
struct Asset {Kind kind;Block data;size_t header=0;};

struct Archive {
    Bytes storage;
    std::string digest;
    std::map<std::string,Asset> content;
    Block get(const std::string &key,Kind kind) const {
        auto it=content.find(key);
        verify(it!=content.end() && it->second.kind==kind,"Missing field resource or incorrect resource type");
        return it->second.data;
    }
    Block audio(const std::string &key) const {
        auto it=content.find("audio/"+key);
        verify(it!=content.end() && (it->second.kind==Audio || it->second.kind==Panned),"Missing field audio");
        return it->second.data;
    }
    // The same prefix feeds the program's motion sampler and the player's
    // skeleton builder. Parent ordering makes cycles impossible.
    static size_t header(Block b) {
        const size_t size=b.n;
        auto bones=b.number(maxJoints,1);
        b.number(256,1);
        auto clips=b.number(64);
        for(unsigned i=0;i<bones;++i) {
            b.get<int32_t>();
            auto parent=b.get<int32_t>();
            verify(parent>=-1 && parent<int(i));
        }
        for(size_t i=0;i<bones*16;++i)verify(std::abs(b.get<float>())<=1e5f);
        for(unsigned i=0;i<clips;i++) {
            b.text();
            size_t count=b.number(4096,2);
            b.take(count*bones*sizeof(Joint));
        }
        return size-b.n;
    }
    void parse(Bytes data) {
        Block b{data.data(),data.size()};
        verify(b.number()==0x31534652,"Unsupported field archive");
        content.clear();digest.clear();
        size_t pixels=0,pcm=0,motions=0;
        unsigned models=0,clips=0;
        while(b.n) {
            auto key=b.text();
            auto kind=Kind(b.number(Material,Image));
            auto block=b.take(b.number(128*1024*1024,1));
            verify(content.size()<4096);
            auto inserted=content.emplace(key,Asset{kind,block});
            verify(inserted.second,"Duplicate field resource");
            if(kind==Rig) {
                auto n=header(block);
                motions+=n;
                verify(++models<=maxModels && motions<=bankLimit);
                inserted.first->second.header=n;
            } else if(kind==Audio || kind==Panned) {
                verify(key.compare(0,6,"audio/")==0 && key.size()>6 && key.size()<=54 &&
                    key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-",6)==key.npos);
                verify(block.n%2==0 && block.n<=16*1024*1024);
                pcm+=block.n*(kind==Panned?4:1);
                verify(++clips<=128 && pcm<=48*1024*1024);
            } else if(kind==Image) {
                verify(block.n>=33 && block.n<=16*1024*1024 &&
                       !std::memcmp(block.p,"\211PNG\r\n\032\n\0\0\0\rIHDR",16));
                auto dim=[](const uint8_t *p)->uint32_t {
                    return (uint32_t(p[0])<<24)|(uint32_t(p[1])<<16)|(uint32_t(p[2])<<8)|p[3];
                };
                auto w=dim(block.p+16),h=dim(block.p+20);
                verify(w && h && w<=4096 && h<=4096);
                pixels+=size_t(w)*h;
                verify(pixels<=48*1024*1024);
            }
        }
        storage.swap(data);
    }
    void load(const Path &tools,const Pack &pack) {
        if(digest==pack.file)return;
        parse(checked(tools,pack.file,".stage",128*1024*1024));
        digest=pack.file;
    }
    void start(const Path &tools,const Pack &pack,Program &instance) const {
        Bytes bank;
        auto &input=instance.input;
        input.modelCount=0;
        std::copy(pack.options.begin(),pack.options.end(),input.options);
        for(auto &[key,item]:content)if(item.kind==Rig) {
            auto &m=input.models[input.modelCount++];
            m.name.set(key.c_str());
            m.bytes=uint32_t(item.header);
            m.offset=uint32_t(bank.size());
            bank.insert(bank.end(),item.data.p,item.data.p+m.bytes);
        }
        instance.open(checked(tools,pack.program,".wasm",512*1024),bank);
    }
};

inline bool bounded(float v,float low,float high) {return v>=low && v<=high;}
inline bool point(V v) {return std::abs(v.x)<=1e4f && std::abs(v.y)<=1e4f && std::abs(v.z)<=1e4f;}
inline bool pose(Joint j) {
    auto q=j.rotation;
    return point(j.offset) && bounded(q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w,.8f,1.2f);
}
inline bool rgba(Color c) {
    return std::abs(c.r)<=16 && std::abs(c.g)<=16 && std::abs(c.b)<=16 && std::abs(c.a)<=16;
}
template<unsigned N> inline const char *string(const String<N> &s,bool allowEmpty=false) {
    verify(std::memchr(s.bytes,0,N) && (allowEmpty || s.bytes[0]),"Invalid field string");
    return s.bytes;
}
inline void validate(const Output &o,bool battle) {
    verify(o.transition<=Output::Retire && (!battle || (o.transition==Output::Stay &&
           o.checkpoint==Output::NoChange && !o.paused)), "A field cannot advance a native battle");
    verify(o.checkpoint<=Output::Clear && o.saveLength<=saveLimit);
    verify(o.partCount<=std::size(o.parts) && o.actorCount<=std::size(o.actors)
        && o.widgetCount<=std::size(o.widgets) && o.cueCount<=std::size(o.cues));
    string(o.world);
    verify(bounded(o.emphasis,0,4) && bounded(o.scale,.01f,64));
    if(!battle)verify(point(o.camera.eye) && point(o.camera.target) && bounded(o.camera.fov,1,160));
    for(unsigned i=0;i<o.partCount;i++) {
        string(o.parts[i].name);
        verify(pose(o.parts[i].transform));
    }
    for(unsigned i=0;i<o.actorCount;i++) {
        const auto &a=o.actors[i];
        string(a.model);string(a.shadow,true);string(a.scan,true);
        verify(a.count>0 && a.count<=maxJoints && pose(a.root) && pose(a.contact) && rgba(a.tint)
            && rgba(a.signal) && std::abs(a.scroll.x)<1e5f && std::abs(a.scroll.y)<1e5f);
        for(unsigned j=0;j<a.count;j++)verify(pose(a.joints[j]),"Invalid field animation pose");
    }
    for(unsigned i=0;i<o.widgetCount;i++) {
        const auto &w=o.widgets[i];
        string(w.image,true);auto caption=string(w.text,true);
        verify(w.parent>=-1 && w.parent<int(i) && bounded(w.width,.01f,16384) &&
            bounded(w.height,.01f,16384) && bounded(w.opacity,0,1) && rgba(w.color) &&
            std::abs(w.x)<=16384 && std::abs(w.y)<=16384 && bounded(w.fontSize,0,144) &&
            !std::strchr(caption,'<') && (w.alignment==0x201 || w.alignment==0x202 || w.alignment==0x204));
    }
    auto cue=[](const Cue &c){
        string(c.clip);
        verify(c.mixer<=Ambience && bounded(c.gain,0,1) && bounded(c.pan,-1,1));
    };
    if(o.loop.clip.bytes[0])cue(o.loop);
    for(unsigned i=0;i<o.cueCount;i++)cue(o.cues[i]);
}
} // namespace reincomp::field
