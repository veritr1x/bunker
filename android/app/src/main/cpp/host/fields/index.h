#pragma once
#include "vm.h"
#include <array>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <string>

namespace reincomp::field {
using Path=std::filesystem::path;
using Bytes=std::vector<uint8_t>;
inline void verify(bool valid,const char *why="Invalid external field data") {
    if(!valid)throw std::runtime_error(why);
}
inline Bytes readFile(const Path &path,size_t maximum) {
    std::ifstream stream(path,std::ios::binary|std::ios::ate);
    verify(bool(stream),"Missing external field file");
    size_t length=stream.tellg();
    verify(length>0 && length<=maximum);
    Bytes data(length);
    verify(bool(stream.seekg(0).read(reinterpret_cast<char *>(data.data()),length)));
    return data;
}
inline bool hashName(const std::string &value,const char *extension) {
    return value.size()==64+std::strlen(extension) && value.substr(64)==extension &&
        value.find_first_not_of("0123456789abcdef")==64;
}
inline Bytes checked(const Path &tools,const std::string &name,const char *ext,size_t max) {
    verify(hashName(name,ext));
    auto data=readFile(tools/"external-files"/name,max);
    verify(rein_field_matches(data.data(),data.size(),name.data()),"Modified field asset. Apply the mod again.");
    return data;
}
struct Block {
    const uint8_t *p=nullptr;
    size_t n=0;
    Block take(size_t bytes) {
        verify(bytes<=n,"Truncated field asset");
        Block b{p,bytes};p+=bytes;n-=bytes;return b;
    }
    template<class T> T get() {
        T v;std::memcpy(&v,take(sizeof(T)).p,sizeof(T));return v;
    }
    uint32_t number(uint32_t high=0x7fffffffU,uint32_t low=0) {
        auto v=get<uint32_t>();verify(v>=low && v<=high);return v;
    }
    std::string text(uint32_t maximum=63,bool empty=false) {
        auto b=take(number(maximum,empty?0:1));
        for(size_t i=0;i<b.n;++i)verify(b.p[i]>=32 && b.p[i]!=127);
        return std::string(reinterpret_cast<const char *>(b.p),b.n);
    }
    template<class T> void read(std::vector<T> &v,size_t count) {
        verify(count<=n/sizeof(T));
        v.resize(count);
        if(count)std::memcpy(v.data(),take(count*sizeof(T)).p,count*sizeof(T));
    }
};
struct Binding {
    bool enemy=false;
    std::string model,portrait;
};
struct SceneSpec {
    unsigned id=0;
    std::string environment;
    bool battle=false;
    std::vector<Binding> actors;
    std::string stage() const {return "/"+environment+"/env";}
    std::string prop() const {return "/containers/other/"+environment+"_gimmick";}
};
struct Pack {
    std::string id,title,subtitle,cover,file,program;
    unsigned chapter=0,quest=0;
    std::array<int32_t,32> options{};
    std::vector<SceneSpec> scenes;
    const SceneSpec *scene(unsigned key) const {
        for(auto &s:scenes)if(s.id==key)return &s;
        return nullptr;
    }
};
inline bool nativeModel(const std::string &s) {
    return s.size()==8 && s[0]>='a' && s[0]<='z' && s[1]>='a' && s[1]<='z' &&
        s.find_first_not_of("0123456789",2)==s.npos;
}
inline std::vector<Pack> decode(const Bytes &bytes) {
    Block b{bytes.data(),bytes.size()};
    verify(b.number()==0x31494652);
    std::vector<Pack> packs(b.number(32,1));
    std::set<std::string> ids;
    std::set<unsigned> chapters,quests,scenes;
    for(auto &p:packs) {
        p.id=b.text(48);
        verify(p.id[0]>='a' && p.id[0]<='z' &&
               p.id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_-")==p.id.npos &&
               ids.insert(p.id).second);
        p.chapter=b.number(0x7fffffff,1);p.quest=b.number(0x7fffffff,1);
        verify(chapters.insert(p.chapter).second && quests.insert(p.quest).second);
        p.title=b.text(400);p.subtitle=b.text(400);p.cover=b.text();
        p.file=b.text(70);p.program=b.text(69);
        verify(hashName(p.file,".stage") && hashName(p.program,".wasm"));
        auto count=b.number(p.options.size());
        for(unsigned i=0;i<count;i++)p.options[i]=b.get<int32_t>();
        p.scenes.resize(b.number(64,1));
        for(auto &s:p.scenes) {
            s.id=b.number(0x7fffffff,1);
            verify(scenes.insert(s.id).second);
            s.environment=b.text(8);
            verify(nativeModel(s.environment));
            s.battle=b.number(1);
            s.actors.resize(b.number(s.battle?2:0));
            for(auto &actor:s.actors) {
                actor.enemy=b.number(1);
                actor.model=b.text(8);
                verify(nativeModel(actor.model) && actor.model.compare(0,2,"ch")==0);
                actor.portrait=b.text(63,true);
            }
        }
    }
    verify(!b.n);
    return packs;
}
inline std::vector<Pack> readIndex(const Path &tools) {
    return decode(readFile(tools/"external-fields.bin",1024*1024));
}
} // namespace reincomp::field
