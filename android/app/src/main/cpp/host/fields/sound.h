#pragma once
#include "asset.h"
#ifdef REINCOMP_HANDHELD_SCENE
#include "mobile_audio.h"
#endif

namespace reincomp::field {
// These are local, mono, 24 kHz PCM samples. Route them into the existing
// mixer groups, including the player's saved effect and music settings.
struct Sound {
    bool silent=true,paused=false;
    P mixer=nullptr,loop=nullptr;
    std::string track;
    std::map<std::string,P> clips;
    std::map<std::pair<unsigned,std::string>,P> players;

    static P clip(World &w,const char *name) {
#ifdef REINCOMP_HANDHELD_SCENE
        auto it=localClips.clips.find(name);
        if(it==localClips.clips.end())throw std::runtime_error("Missing field audio");
        return w.keep(it->second);
#else
        auto raw=assets.audio(name);
        int count=int(raw.n/2);
        std::vector<float> pcm(count);
        for(auto &sample:pcm)sample=raw.get<int16_t>()/32768.f;
        auto resource=w.resource(FIELD_ENGINE("AudioClip::Construct_Internal",P(*)())());
        FIELD_ENGINE("AudioClip::CreateUserSound",void(*)(P,P,int,int,int,uint8_t))(
            resource,unity.string_new(name),count,1,24000,0);
        auto data=array(klass("Single","System"),count,pcm.data(),count*sizeof(float));
        if(!FIELD_ENGINE("AudioClip::SetData",uint8_t(*)(P,P,int,int))(resource,data,count,0))
            throw std::runtime_error("field audio samples");
        // A one-shot has no serialized reference until its first tap.
        // The battle's loading sweep must not remove it in the meantime.
        FIELD_ENGINE("Object::set_hideFlags",void(*)(P,int))(resource,32);
        return resource;
#endif
    }
    static P field(P owner,const char *key) {
        if(!owner)return nullptr;
        auto f=unity.class_get_field_from_name(unity.object_get_class(owner),key);
        return f?U::read<P>(owner,unity.field_get_offset(f)):nullptr;
    }
    static P source(World &w,P mixer,const char *group,const char *name) {
        auto bus=field(mixer,group);
        if(!alive(bus))throw std::runtime_error("missing audio mixer group");
        auto audio=w.keep(add(w.node(name),klass("AudioSource")));
        FIELD_ENGINE("AudioSource::set_playOnAwake",void(*)(P,uint8_t))(audio,0);
        FIELD_ENGINE("AudioSource::set_spatialBlend",void(*)(P,float))(audio,0);
        FIELD_ENGINE("AudioSource::set_outputAudioMixerGroup",void(*)(P,P))(audio,bus);
        return audio;
    }
    P bus(World &w,const Cue &cue) {
        auto pair=std::make_pair(cue.mixer,std::string(cue.clip.bytes));
        auto it=players.find(pair);
        if(it!=players.end())return it->second;
        verify(players.size()<128,"Too many field sound sources");
        static const char *groups[]={"_seForGameControl","_bgmControl","_environment2DControl"};
        auto audio=source(w,mixer,groups[cue.mixer],cue.clip.bytes);
        players.emplace(pair,audio);
        return audio;
    }
    P sample(World &w,const std::string &name) {
        auto &cached=clips[name];
        if(!cached)cached=clip(w,name.c_str());
        return cached;
    }
    void open(World &w,const Output &o) {
        try {
            auto go=find("/audio_manager");
            if(!go)return;
            auto manager=component(go,klass("AudioManager","Dark.Audio"));
            auto group=field(manager,"_audioMixerManager");
            if(!group)return;
            mixer=w.keep(group);
            if(o.loop.clip.bytes[0]) {
                track=o.loop.clip.bytes;
                loop=bus(w,o.loop);
                auto ambient=sample(w,track);
                FIELD_ENGINE("AudioSource::set_clip",void(*)(P,P))(loop,ambient);
                FIELD_ENGINE("AudioSource::set_loop",void(*)(P,uint8_t))(loop,1);
                FIELD_ENGINE("AudioSource::set_volume",void(*)(P,float))(loop,0);
                FIELD_ENGINE("AudioSource::PlayHelper",void(*)(P,uint64_t))(loop,0);
            }
            silent=false;
        } catch(const std::exception &e) {
            host->log(e.what());
            unity.failed=false;
        }
    }
    void play(P bus,P cue,float gain,float pan=0) {
        if(silent||!alive(bus)||!alive(cue))return;
#ifdef REINCOMP_HANDHELD_SCENE
        localClips.play(bus,cue,gain,pan);
#else
        FIELD_ENGINE("AudioSource::set_panStereo",void(*)(P,float))(bus,pan);
        FIELD_ENGINE("AudioSource::PlayOneShotHelper",void(*)(P,P,float))(bus,cue,gain);
#endif
    }
    void pause(bool on) {
        if(silent||on==paused)return;
        for(auto &pair:players) {
            auto source=pair.second;
            if(on)FIELD_ENGINE("AudioSource::Pause",void(*)(P))(source);
            else FIELD_ENGINE("AudioSource::UnPause",void(*)(P))(source);
        }
        paused=on;
    }
    void apply(World &w,const Output &o) {
        if(silent)return;
        try {
            pause(o.paused);
            if(paused)return;
            if(loop)FIELD_ENGINE("AudioSource::set_volume",void(*)(P,float))(loop,o.loop.gain);
            for(unsigned i=0;i<o.cueCount;i++) {
                const auto &cue=o.cues[i];
                auto sound=sample(w,cue.clip.bytes);
                play(bus(w,cue),sound,cue.gain,cue.pan);
            }
        } catch(const std::exception &e) {
            host->log(e.what());unity.failed=false;silent=true;
        }
    }
};
} // namespace reincomp::field
