#pragma once
#include "mod_story_data.h"
#include <map>
#include <sstream>

namespace reincomp::stories {
struct Change {
    int target=-1;
    bool fired=false, suspend=false, finish=false;
    int battle=-1;
    void merge(Change b) {
        if (b.target>=0) target=b.target;
        if (b.battle>=0) battle=b.battle;
        fired|=b.fired;
        suspend|=b.suspend;
        finish|=b.finish;
    }
};
struct ActorPlace { Ground at; float yaw; int waypoint; };
struct Place {
    Ground at;
    float yaw=0;
    uint64_t visited=0;
    std::map<string,ActorPlace> actors{};
};

using local::signedIn;

// Use stable authored names on disk, local array offsets only while playing.
// A schema revision gets a separate file. Author updates can reorder scenes,
// inputs and actions without turning one flag into another.
struct Progress {
    const Campaign *spec=nullptr;
    std::vector<int> values;
    int root=-1,current=-1,world=-1,page=0;
    bool complete=false, pending=false, unsaved=false, recovered=false;
    int64_t cursor=0;
    int latestQuest=0;
    int64_t startedAt=0,handledStart=0;
    std::map<int,Place> places;
    Path folder,file;
    string profile;

    bool allows(const Tests &tests) const {
        for (auto &t:tests) if (values[t.key]<t.lo || values[t.key]>t.hi) return false;
        return true;
    }
    string expand(const string &text) const {
        if (!spec || text.find('{')==string::npos) return text;
        string result;
        for (size_t i=0;i<text.size();) {
            if (text[i]=='{') {
                auto end=text.find('}',i+1);
                if (end!=string::npos && end-i<=49) {
                    auto key=text.substr(i+1,end-i-1);
                    auto &names=spec->names;
                    auto p=std::find(names.begin(),names.end(),key);
                    if (p!=names.end()) {
                        result+=std::to_string(values[p-names.begin()]);
                        i=end+1;
                        continue;
                    }
                }
            }
            result+=text[i++];
        }
        return result;
    }
    bool enabled(int id) const {
        const auto &a=spec->actions.at(id);
        return allows(a.when) && a.guard.eval(values);
    }
    void update(const Action &a) {
        // Calculations in one action read the same pre-action snapshot.
        std::array<int,16> results;
        for (size_t i=0;i<a.calc.size();++i) results[i]=a.calc[i].second.eval(values);
        for (auto [key,n]:a.assign) values[key]=n;
        for (auto [key,n]:a.add) values[key]=std::clamp(values[key]+n,-1000000,1000000);
        for (size_t i=0;i<a.calc.size();++i) values[a.calc[i].first]=results[i];
    }
    Change apply(int id) {
        if (!enabled(id)) return {};
        const auto &a=spec->actions[id];
        update(a);
        for (int call:a.run) if (enabled(call)) update(spec->actions[call]);
        return {a.target,true,a.suspend || bool(a.battle.quest),a.finish,a.battle.quest?id:-1};
    }
    Change signal(Signal kind,int source=-1,int target=-1,int quest=0) {
        Change change;
        for (auto &e:spec->events) {
            if (e.signal!=kind || (e.scene>=0 && e.scene!=source) ||
                (e.target>=0 && e.target!=target) || (e.quest && e.quest!=quest)) continue;
            change.merge(apply(e.action));
            if (change.finish || change.suspend || change.target>=0) break;
        }
        return change;
    }
    void finish() {
        root=current=world=-1;
        page=0;
        complete=true;
        pending=false;
        places.clear();
    }
    void reset() {
        values=spec->defaults;
        finish();
        complete=false;
        // Do not replay prior quest results on a deliberate restart.
    }
    void arrive(int next,int background,bool resume=false) {
        current=next;
        world=background;
        complete=false;
        if (!resume || pending) {
            page=0;
            pending=false;
            signal(Signal::Enter,next);
        }
    }

    static uint32_t check(const string &data) {
        uint32_t sum=2166136261u;
        for (unsigned char ch:data) sum=(sum^ch)*16777619u;
        return sum;
    }
    string encode() const {
        string data="RCQ2";
        auto write=[&](auto n){data.append(reinterpret_cast<const char *>(&n),sizeof(n));};
        auto text=[&](const string &key){write(uint32_t(key.size()));data+=key;};
        auto reference=[&](int index){text(index<0?string{}:spec->screen(index).key);};
        text(spec->id);
        write(spec->revision);
        write(cursor);
        reference(root); reference(current); reference(world);
        write(page); write(int(complete)); write(int(pending));
        write(spec->writable);
        for (int i=0;i<spec->writable;++i) { text(spec->names[i]); write(values[i]); }
        write(uint32_t(places.size()));
        for (auto &[scene,p]:places) {
            reference(scene);
            write(p.at.x); write(p.at.z); write(p.yaw); write(p.visited);
            write(uint32_t(p.actors.size()));
            for (auto &[id,actor]:p.actors) {
                text(id); write(actor.at.x); write(actor.at.z); write(actor.yaw); write(actor.waypoint);
            }
        }
        write(check(data));
        return data;
    }
    void decode(string data) {
        bool actors=data.compare(0,4,"RCQ2")==0;
        Reader::require(data.size()>=8 && (actors || data.compare(0,4,"RCQ1")==0));
        auto hash=Reader{data,data.size()-4}.get<uint32_t>();
        data.resize(data.size()-4);
        Reader::require(check(data)==hash);
        Reader r{data,4};
        r.require(r.id()==spec->id && r.word()==spec->revision);
        // A restored campaign can predate the local install. Use the install
        // time only for a new save, or a pending result could be skipped.
        cursor=r.epoch();
        root=spec->scene(r.text()); current=spec->scene(r.text()); world=spec->scene(r.text());
        page=r.word(65535); complete=r.word(1); pending=r.word(1);
        if (current<0) { root=world=-1; page=0; pending=false; }
        values=spec->defaults;
        for (int i=r.word(128);i;--i) {
            auto name=r.id();
            int value=r.integer();
            auto end=spec->names.begin()+spec->writable;
            auto key=std::find(spec->names.begin(),end,name);
            if (key!=end) values[key-spec->names.begin()]=value;
        }
        places.clear();
        for (int i=r.word();i;--i) {
            int scene=spec->scene(r.id());
            Place p{{r.real(-20000,20000),r.real()},r.real(-720,720),r.get<uint64_t>()};
            if (actors) for (int j=r.word(512);j;--j) {
                auto id=r.id();
                p.actors[id]={{r.real(),r.real()},r.real(-720,720),r.word(63)};
            }
            if (scene>=0) {
                const auto &l=spec->screen(scene).level;
                if (!l || l.walkable(p.at)) places[scene]=p;
            }
        }
        r.require(r.pos==data.size());
    }

    static bool replace(const Path &dest,const string &data) {
        Path tmp=dest;
        tmp+=".tmp";
        std::error_code ec;
        if (std::filesystem::is_symlink(tmp,ec) || std::filesystem::is_symlink(dest,ec)) return false;
        std::ofstream out(tmp,std::ios::binary|std::ios::trunc);
        if (!out || !out.write(data.data(),data.size())) return false;
        out.close();
        if (!out) return false;
        std::filesystem::rename(tmp,dest,ec);
        return !ec;
    }
    bool save() {
        unsaved=true;
        if (file.empty() || signedIn(folder)!=profile) return false;
        auto data=encode();
        if (data.size()>6*1024*1024) return false;
        auto previous=bytes(file,6*1024*1024);
        if (previous!=data) {
            auto backup=file; backup+=".bak";
            if (!recovered && !previous.empty() && !replace(backup,previous)) return false;
            if (!replace(file,data)) return false;
        }
        unsaved=recovered=false;
        return true;
    }
    void consume(const string &journal) {
        int64_t serial;
        int code,quest;
        std::istringstream entries(journal);
        while (entries>>serial>>code>>quest) {
            if (serial<=cursor || code<1 || code>4 || quest<=0) continue;
            cursor=serial;
            // Only a start followed by its own recorded result may bring a
            // suspended campaign back over the native Subquests screen.
            auto change=signal(Signal(int(Signal::QuestStart)+code-1),current,-1,quest);
            // Try Again can complete several runs before the player presses
            // Done. A prior win may already have advanced past the scene
            // that handles it. Keep that match within this one retry chain.
            if (code==1) {
                if (latestQuest!=quest || startedAt) handledStart=0;
                startedAt=serial;
            } else {
                if (latestQuest!=quest || !startedAt) handledStart=0;
                else if (change.fired) handledStart=startedAt;
                startedAt=0;
            }
            latestQuest=quest;
            if (change.finish) finish();
            else if (change.target>=0) {
                current=change.target;
                page=0;
                pending=true;
                complete=false;
            }
        }
    }
    void open(const Campaign &campaign,const Path &saveFolder) {
        *this={};
        spec=&campaign;
        cursor=spec->since;
        values=spec->defaults;
        folder=saveFolder;
        profile=signedIn(folder);
        if (profile.empty()) { unsaved=true; return; }
        file=folder/("external-"+profile+"-"+spec->id+"-"+std::to_string(spec->revision)+".progress");
        auto data=bytes(file,6*1024*1024);
        std::error_code ec;
        auto backup=file; backup+=".bak";
        if (!data.empty() || std::filesystem::exists(file,ec) || std::filesystem::exists(backup,ec)) {
            try { decode(std::move(data)); }
            catch (const std::exception &) {
                recovered=true;
                try { decode(bytes(backup,6*1024*1024)); }
                catch (const std::exception &) { reset(); cursor=spec->since; }
            }
        }
        auto before=cursor;
        consume(bytes(folder/("external-"+profile+".events"),32768));
        if (cursor!=before) save();
    }
    bool resume(int requested) const { return current>=0 && (root<0 || root==requested); }
};

// The in-memory handoff ends on a manual selection or a process restart.
// The ordinary Continue button still works in either case.
struct QuestReturn {
    string profile,pack,root;
    int revision=0,chapter=0,quest=0;
    int64_t cursor=0;
    bool left=false;
    float visible=0;
    void expect(const Progress &p,const NativeBattle &battle) {
        *this={};
        if (p.unsaved || p.profile.empty() || p.root<0) return;
        profile=p.profile;
        pack=p.spec->id;
        revision=p.spec->revision;
        root=p.spec->screen(p.root).key;
        chapter=battle.title.empty()?0:battle.chapter;
        quest=battle.quest;
        cursor=p.cursor;
    }
    bool matches(const Progress &p,int target) const {
        return left && quest && profile==p.profile && pack==p.spec->id && revision==p.spec->revision &&
            p.spec->scene(root)==target && p.resume(target) && p.handledStart>cursor &&
            p.latestQuest==quest && !p.startedAt && !p.unsaved;
    }
};
} // namespace reincomp::stories
