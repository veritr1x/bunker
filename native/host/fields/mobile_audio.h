#pragma once
#include "asset.h"

namespace reincomp::field {
// Mobile retains Unity's local WAV reader and the game's mixer groups, but
// omits AudioClip.Create, SetData and the source pan control.
inline std::vector<uint8_t> wave(Block pcm,int channel) {
    const unsigned channels=channel?2:1;
    if((pcm.n&1) || pcm.n>16*1024*1024)throw std::runtime_error("Invalid sound data");
    const unsigned size=unsigned(pcm.n)*channels;
    std::vector<uint8_t> bytes(44+size);
    auto put=[&](int start,unsigned n,int width=4) {
        for(int i=0;i<width;++i)bytes[start+i]=uint8_t(n>>(8*i));
    };
    std::memcpy(bytes.data(),"RIFF",4);
    put(4,size+36);
    std::memcpy(bytes.data()+8,"WAVEfmt ",8);
    put(16,16);put(20,1,2);put(22,channels,2);put(24,24000);
    put(28,48000*channels);put(32,2*channels,2);put(34,16,2);
    std::memcpy(bytes.data()+36,"data",4);put(40,size);
    if(!channel)std::memcpy(bytes.data()+44,pcm.p,pcm.n);
    else for(size_t i=0;i<pcm.n;i+=2)
        std::memcpy(bytes.data()+44+2*i+(channel>0?2:0),pcm.p+i,2);
    return bytes;
}

struct LocalClips {
    struct Job {
        std::string name;
        int channel;
        std::filesystem::path path;
        uint32_t request=0,clip=0;
    };
    std::filesystem::path directory;
    std::vector<Job> jobs;
    std::map<std::string,P> clips;
    std::map<P,P> right;
    bool loaded=false;
    float waiting=0;

    static std::string url(const std::filesystem::path &path) {
        auto text=path.generic_u8string();
        std::string result=text.front()=='/'?"file://":"file:///";
        for(unsigned char c:text) {
            if((c>='a'&&c<='z') || (c>='A'&&c<='Z') || (c>='0'&&c<='9') ||
               std::strchr("/_.-:",c))result+=char(c);
            else {
                constexpr char hex[]="0123456789ABCDEF";
                result+='%';result+=hex[c>>4];result+=hex[c&15];
            }
        }
        return result;
    }
    void begin(U &u,Job &j) {
        auto bytes=wave(assets.audio(j.name),j.channel);
        std::ofstream out(j.path,std::ios::binary|std::ios::trunc);
        out.write(reinterpret_cast<const char*>(bytes.data()),bytes.size());
        out.close();
        if(!out)throw std::runtime_error("Cannot prepare local field audio");
        int wav=20;
        auto create=u.method(u.klass("UnityEngine.Networking","UnityWebRequestMultimedia"),"GetAudioClip",2);
        auto request=u.call(create,nullptr,{u.string_new(url(j.path).c_str()),&wav});
        if(!request)throw std::runtime_error("Could not create local sound request");
        j.request=u.gchandle_new(request,0);
        u.call(u.method(u.object_get_class(request),"SendWebRequest"),request);
        if(u.failed)throw std::runtime_error("Could not read local sounds");
    }
    void dispose(Job &j,bool cancel) {
        if(j.request) {
            U u=unity;
            u.failed=false;
            auto r=u.gchandle_get_target(j.request);
            if(r) {
                auto k=u.object_get_class(r);
                if(cancel)u.call(u.method(k,"Abort"),r);
                u.call(u.method(k,"Dispose"),r);
            }
            u.gchandle_free(j.request);
            j.request=0;
        }
        std::error_code ec;
        std::filesystem::remove(j.path,ec);
    }
    void close() {
        for(auto &j:jobs) {
            dispose(j,true);
            if(j.clip) {
                destroy(unity.gchandle_get_target(j.clip));
                unity.gchandle_free(j.clip);
            }
        }
        jobs.clear();clips.clear();right.clear();
        waiting=0;loaded=false;
    }
    bool ready(float dt) {
        if(loaded)return true;
        try {
            if(jobs.empty()) {
                std::filesystem::create_directories(directory);
                // Never derive a local filename from a pack label.
                auto queue=[&](const std::string &name,int channel) {
                    auto path=directory/(std::to_string(jobs.size())+".wav");
                    jobs.push_back({name,channel,path});
                };
                for(auto &[key,asset]:assets.content) {
                    if(asset.kind==Audio)queue(key.substr(6),0);
                    if(asset.kind==Panned){queue(key.substr(6),-1);queue(key.substr(6),1);}
                }
            }
            waiting+=std::clamp(dt,0.f,.1f);
            if(waiting>12.f)throw std::runtime_error("Timed out reading field sounds");
            U u=unity;
            int pending=0;
            for(auto &j:jobs) {
                if(j.clip)continue;
                if(!j.request) {
                    if(pending<6){begin(u,j);++pending;}
                    continue;
                }
                auto r=u.gchandle_get_target(j.request);
                auto k=u.object_get_class(r);
                if(!u.value<bool>(u.call(u.method(k,"get_isDone"),r))) {++pending;continue;}
                auto handler=u.klass("UnityEngine.Networking","DownloadHandlerAudioClip");
                auto clip=u.call(u.method(handler,"GetContent",1),nullptr,{r});
                if(!alive(clip))throw std::runtime_error("Could not decode local sounds");
                j.clip=u.gchandle_new(clip,0);
                FIELD_ENGINE("Object::set_hideFlags",void(*)(P,int))(clip,32);
                dispose(j,false);
            }
            if(pending)return false;
            for(auto &j:jobs) {
                auto clip=unity.gchandle_get_target(j.clip);
                if(j.channel>0)right[clips.at(j.name)]=clip;
                else clips[j.name]=clip;
            }
        } catch(const std::exception &e) {
            host->log(e.what());
            close();
        }
        loaded=true;
        return true;
    }
    void play(P source,P clip,float gain,float pan) {
        auto one=FIELD_ENGINE("AudioSource::PlayOneShotHelper",void(*)(P,P,float));
        auto other=right.find(clip);
        if(other==right.end()){one(source,clip,gain);return;}
        pan=std::clamp(pan,-1.f,1.f);
        one(source,clip,gain*std::sqrt(.5f*(1.f-pan)));
        one(source,other->second,gain*std::sqrt(.5f*(1.f+pan)));
    }
};
inline LocalClips localClips;
} // namespace reincomp::field
