#pragma once
#include "scene.h"
#include "battle.h"
#include "canvas.h"
#include "sound.h"
#include "../mod_session.h"
#include <atomic>

namespace reincomp::field {
// The game selects the scene and issues rewards. A checkpoint can only
// restore this program's state inside the scene already selected by the game.
struct Save {
    Path file;
    void select(const Path &tools,const Path &folder,const Pack &pack) {
        auto profile=reincomp::local::signedIn(folder);
        if(profile.empty())profile=reincomp::local::signedIn(tools);
        file=folder/("external-"+(profile.empty()?"local":profile)+"-"+pack.id+".run");
        std::error_code ec;
        auto previous=folder/(pack.id+".run");
        if(!std::filesystem::exists(file,ec) && std::filesystem::is_regular_file(previous,ec) &&
           !std::filesystem::is_symlink(previous,ec) && std::filesystem::file_size(previous,ec)<=saveLimit)
            std::filesystem::rename(previous,file,ec);
    }
    void clear() {
        std::error_code ec;
        if(!file.empty())std::filesystem::remove(file,ec);
    }
    void load(Input &in) {
        std::error_code ec;
        if(std::filesystem::is_symlink(file,ec))return;
        std::ifstream stream(file,std::ios::binary|std::ios::ate);
        if(!stream)return;
        auto length=size_t(stream.tellg());
        if(length<=saveLimit && stream.seekg(0).read(reinterpret_cast<char *>(in.save),length))
            in.saveLength=uint32_t(length);
    }
    void store(const Output &o) {
        if(o.checkpoint==Output::Clear) {clear();return;}
        if(o.checkpoint!=Output::Write)return;
        auto pending=file;pending+=".new";
        std::error_code ec;
        if(std::filesystem::is_symlink(pending,ec))return;
        std::ofstream f(pending,std::ios::binary|std::ios::trunc);
        f.write(reinterpret_cast<const char*>(o.save),o.saveLength);
        f.close();
        if(f)std::filesystem::rename(pending,file,ec);
        if(!f||ec)host->log("External field checkpoint could not be saved");
    }
};

inline void retire() {
    auto story=unity.klass("Dark.Kernel","Story");
    auto thread=unity.klass("Dark.Kernel","Thread");
    unity.set(unity.method(story,"set_IsRetire",1),nullptr,true);
    auto token=unity.call(unity.method(thread,"GetToken"));
    if(token)unity.call(unity.method(story,"RetireStory",1),nullptr,{unity.object_unbox(token)});
}
inline void advance() {
    auto k=unity.klass("Dark","KernelGameplay");
    auto move=unity.method(k,"MoveToNextScene",1);
    bool skip=false;
    unity.call(move,nullptr,{&skip});
}

struct Session {
    World world;
    BattleView battle;
    Program program;
    Save save;
    Scene scene;
    CanvasView canvas;
    Sound sound;
    const SceneSpec *spec=nullptr;
    float wait=0;
    bool created=false;

    void open(const Path &tools,const Path &folder,const Pack &pack,const SceneSpec &sceneSpec,bool touch) {
        spec=&sceneSpec;
        save.select(tools,folder,pack);
        assets.start(tools,pack,program);
        auto &input=program.input;
        input.scene=spec->id;input.battle=spec->battle;input.touch=touch;
        if(!spec->battle)save.load(input);
    }
    void close() {
        if(spec && spec->battle)battle.restore();
        world.close();
    }
    // Stay, Advance or Retire. A battle overlay can only end its own visuals.
    enum { Finished=3 };
    unsigned frame(const ReincompSceneInput &controls) {
        auto &in=program.input;
        in.controls=controls;
        if(spec->battle) {
            if(!world.root) {
                wait+=std::clamp(controls.dt,.001f,.1f);
                auto go=find(spec->stage().c_str());
                if(!go)return wait<20?unsigned(Output::Stay):unsigned(Finished);
                battle.open(world,go);
            }
            if(!alive(battle.environment)||!alive(world.root))return Finished;
            if(!battle.capture(world,*spec,in))return Output::Stay;
        } else {
            if(!world.root)world.open(true);
            visible(find("/containers/other/ev_common_title_ugui(Clone)"),false);
            visible(find("/containers/headupdisplay/auto_novel_button"),false);
            in.scaledTime=controls.dt;
        }
        auto &out=program.tick();
        validate(out,spec->battle);
        if(!created) {
            scene.open(world,out);
            canvas.open(world,out,spec->battle);
            sound.open(world,out);
            created=true;
        }
        scene.apply(out);
        if(!spec->battle)world.view(out.camera);
        canvas.apply(world,out);
        sound.apply(world,out);
        if(unity.failed)throw std::runtime_error("External field presentation failed");
        if(!spec->battle)save.store(out);
        return out.transition;
    }
};

struct Runner {
    Path tools,folder;
    std::vector<Pack> packs;
    std::unique_ptr<Session> current;
    Chapter card;
    std::atomic<const Pack *> selected{nullptr};
    std::atomic<unsigned> pending{0},fresh{0};
    std::atomic<bool> walking{false};

    const Pack *chapter(unsigned id) const {
        for(auto &p:packs)if(p.chapter==id)return &p;
        return nullptr;
    }
    const Pack *quest(unsigned id) const {
        for(auto &p:packs)if(p.quest==id)return &p;
        return nullptr;
    }
    const Pack *scene(unsigned id) const {
        for(auto &p:packs)if(p.scene(id))return &p;
        return nullptr;
    }
    void select(const Pack *pack,uintptr_t view) {
        if(selected.load()!=pack || card.request.load()!=view) {
            selected.store(pack);
            card.select(pack?view:0);
        }
    }
    void request(unsigned id) {
        auto pack=scene(id);
        walking.store(pack && !pack->scene(id)->battle);
        pending.store(pack?id:0);
    }
    void enter(const Path &path,const Path &save) {
        packs=readIndex(path);
        tools=path;
        folder=save;
    }
    void stop() {
        if(current) {
            current->close();
            current.reset();
        }
#ifdef REINCOMP_HANDHELD_SCENE
        if(localClips.loaded || !localClips.jobs.empty())localClips.close();
#endif
    }
    void close() {
        request(0);fresh=0;
        stop();card.detach();select(nullptr,0);
        assets=Archive{};
        packs.clear();
        unity.failed=false;
    }
    void menu() {
        try {
            auto pack=selected.load();
            if(pack && card.changed.load())assets.load(tools,*pack);
            card.frame(pack?pack->cover.c_str():"");
            if(!pack && !current && !card.view && !assets.digest.empty())assets=Archive{};
        } catch(const std::exception &e) {
            // The phone polls the current selection. Keep the failed request
            // until the user changes tabs so a broken cover is tried once.
            host->log(e.what());
            card.retry=0;card.changed.store(false);card.detach();
            unity.failed=false;
        }
    }
    void render(const ReincompSceneInput &input,bool touch) {
        if(auto start=quest(fresh.exchange(0))) {
            Save marker;
            marker.select(tools,folder,*start);marker.clear();
        }
        auto id=pending.load();
        if(current && current->spec->id!=id)stop();
        auto pack=scene(id);
        if(!pack) {menu();return;}
        auto &spec=*pack->scene(id);
        try {
            if(card.view || selected.load()) {card.detach();select(nullptr,0);}
            assets.load(tools,*pack);
#ifdef REINCOMP_HANDHELD_SCENE
            localClips.directory=tools/"external-field-audio"/pack->id;
            if(!localClips.ready(input.dt))return;
#endif
            if(!current) {
                current=std::make_unique<Session>();
                current->open(tools,folder,*pack,spec,touch);
            }
            unsigned result=current->frame(input);
            if(result==Output::Stay)return;
            request(0);stop();
            if(result==Output::Retire)retire();
            if(result==Output::Advance)advance();
        } catch(const std::exception &e) {
            host->log(e.what());
            request(0);stop();unity.failed=false;
            if(!spec.battle)retire();
        }
    }
};
} // namespace reincomp::field
