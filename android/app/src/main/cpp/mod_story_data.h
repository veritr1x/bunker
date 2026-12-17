#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "mod_campaign_data.h"
#include "mod_session.h"

namespace reincomp::stories {
using std::string;
using Path=std::filesystem::path;
struct Link { string label, description; int target, x=0,slot=0; bool direct=false; };
struct Picturebook {
    struct Knot { int x,y; };
    struct Cue { int y,radius,zoom; bool enter; };
    std::vector<Knot> path;
    std::vector<Cue> cues;
    int speed=280,stride=128;
    bool sequence=true;
    string marker,frame;

    // Map coordinates are measured from the top left of the author's deck.
    float floor(float x) const {
        auto end=std::lower_bound(path.begin(),path.end(),x,[](Knot p,float v){return p.x<v;});
        if (end==path.end()) return float(path.back().y);
        if (end==path.begin()) return float(end->y);
        auto begin=end-1;
        return begin->y+(end->y-begin->y)*(x-begin->x)/(end->x-begin->x);
    }
};
struct Walk {
    string deck, actor, nearLayer;
    int width=0, spawn=0, floor=0, height=0, frames=0;
    bool guide=true;
    int left=0,right=0;
    bool spatial() const { return deck.size()>64 && deck.compare(64,string::npos,".field")==0; }
    std::vector<Link> stops;
    Picturebook picture;
    bool illustrated() const { return !picture.path.empty(); }
};
struct Scene {
    string title, speaker, text, image, portrait, music;
    std::vector<Link> choices;
    Walk walk;
    int campaign=-1;
};
struct Book {
    std::vector<Link> menu;
    std::vector<Scene> scenes;
    std::vector<Campaign> campaigns;
    int chapter(const Link &link) const {
        int idx=scenes.at(link.target).campaign;
        if (idx>=0) for (auto &a:campaigns[idx].actions)
            if (!a.battle.title.empty()) return a.battle.chapter;
        return 0;
    }
    // The native Menu has one spare row of three buttons. Keep every
    // remaining entry accessible through the third button on longer lists.
    bool menuSlot(int index) {
        if (index<0) return !menu.empty();
        if (index>2 || index>=int(menu.size())) return false;
        if (index==2 && menu.size()>3) menu.erase(menu.begin(),menu.begin()+2);
        else menu={menu[index]};
        return true;
    }
    bool filter(bool subquests,int selected=0) {
        menu.erase(std::remove_if(menu.begin(),menu.end(),[&](const Link &entry) {
            return (entry.slot && entry.slot!=(subquests?1:2)) || chapter(entry)!=selected;
        }),menu.end());
        return !menu.empty();
    }
};

inline string bytes(const Path &file,size_t limit) { return local::read(file,limit); }

// Paired with external_mods/stories.py. Validate the entire graph before taking input.
struct Reader {
    const string &data;
    size_t pos=0;
    static void require(bool ok) {
        if (!ok) throw std::runtime_error("Invalid external scene index");
    }
    template<class T> T get() {
        require(data.size()-pos>=sizeof(T));
        T n;
        std::memcpy(&n,data.data()+pos,sizeof(T));
        pos+=sizeof(T);
        return n;
    }
    int word(int max=65535,int min=0) {
        auto n=get<uint32_t>();
        require(n<=uint32_t(max) && n>=uint32_t(min));
        return int(n);
    }
    uint32_t color() { return get<uint32_t>(); }
    float real(float lo=-1000,float hi=1000) {
        float n=get<float>();
        require(n>=lo && n<=hi);
        return n;
    }
    int integer() {
        auto n=get<int32_t>();
        require(n>=-1000000 && n<=1000000);
        return n;
    }
    int64_t epoch() {
        auto n=get<int64_t>();
        require(n>=0);
        return n;
    }
    static bool validId(const string &name) {
        return !name.empty() && name.size()<=48 && name[0]>='a' && name[0]<='z' &&
               name.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_-")==string::npos;
    }
    string id() {
        string name=text();
        require(validId(name));
        return name;
    }
    string text() {
        size_t n=word();
        require(n<=data.size()-pos);
        string result=data.substr(pos,n);
        pos+=n;
        require(result.find('\0')==string::npos);
        return result;
    }
    string file(std::initializer_list<const char *> types={".png",".jpg",".jpeg"}) {
        string name=text();
        if (name.empty()) return {};
        require(name.size()>64 && name.find_first_not_of("0123456789abcdef")==64);
        for (auto extension:types) if (name.compare(64,string::npos,extension)==0) return name;
        throw std::runtime_error("Invalid external asset");
    }
    Book decode() {
        bool pictures=data.compare(0,4,"RCS6")==0;
        bool articulated=pictures || data.compare(0,4,"RCS5")==0;
        bool formulas=articulated || data.compare(0,4,"RCS4")==0;
        bool extended=formulas || data.compare(0,4,"RCS3")==0;
        require(data.size()<=16*1024*1024 && (extended || data.compare(0,4,"RCS2")==0));
        pos=4;
        Book b;
        for (int i=word(65535,1);i;--i) b.menu.push_back({text(),text(),word()});
        int count=word(65535,1);
        for (auto &entry:b.menu) require(entry.target<count);
        for (int i=0;i<count;++i) {
            b.scenes.emplace_back();
            auto &s=b.scenes.back();
            s.title=text(); s.speaker=text(); s.text=text();
            s.image=file(); s.portrait=file(); s.music=file({".ogg",".wav",".mp3"});
            for (int j=word();j;--j) s.choices.push_back({text(),{},word(count-1)});
            if (!word(1)) continue;
            auto &w=s.walk;
            w.deck=file({".field",".png",".jpg",".jpeg"});
            w.actor=file({".field",".png",".jpg",".jpeg"});
            w.nearLayer=file();
            require(!w.deck.empty() && !w.actor.empty() && s.choices.empty());
            require(w.spatial()==(w.actor.substr(64)==".field"));
            w.width=word(16384,1280); w.spawn=word(w.width-40,40); w.floor=word(710,120);
            w.height=word(480,24); w.frames=word(64,1);
            w.guide=word(1);
            w.left=word(w.width-41,40);
            w.right=word(w.width-40,w.left+1);
            require(w.spawn>=w.left && w.spawn<=w.right);
            for (int j=word(64,1);j;--j) {
                int x=word(w.right,w.left);
                w.stops.push_back({text(),{},word(count-1),x});
            }
        }
        if (extended) {
            for (auto &m:b.menu) {
                int style=word(articulated?5:2);
                m.slot=style%3;
                m.direct=style>=3;
            }
            std::set<string> names;
            for (int i=word(256);i;--i) {
                auto c=readCampaign(*this,count,formulas,articulated);
                require(names.insert(c.id).second);
                for (int j=c.base;c.owns(j);++j) {
                    auto &s=b.scenes[j];
                    require(s.campaign<0);
                    s.campaign=int(b.campaigns.size());
                    for (auto &choice:s.choices) require(c.owns(choice.target));
                    for (auto &stop:s.walk.stops) require(c.owns(stop.target));
                    if (c.screen(j).level || c.screen(j).custom)
                        require(!s.walk.width && s.choices.empty());
                }
                b.campaigns.push_back(std::move(c));
            }
        }
        if (pictures) for (int i=word(count,1);i;--i) {
            auto &w=b.scenes[word(count-1)].walk;
            require(w.width>0 && !w.spatial() && !w.illustrated());
            auto &p=w.picture;
            int last=w.left-1;
            for (int j=word(256,2);j;--j) {
                last=word(w.right,last+1);
                p.path.push_back({last,word(720)});
            }
            require(p.path.front().x==w.left && last==w.right);
            p.speed=word(800,40);
            p.stride=word(640,8);
            p.sequence=word(1);
            p.marker=file();
            p.frame=file();
            for (size_t j=0;j<w.stops.size();++j)
                p.cues.push_back({word(721)-1,word(320,16),word(150,100),bool(word(1))});
        }
        require(pos==data.size());
        return b;
    }
};
} // namespace reincomp::stories
