#pragma once
// Typed extension to RCS2. No code, reflection names or absolute paths cross
// the pack boundary. Scene references stay in their own campaign's range.
#include "mod_formula.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <set>
#include <string>
#include <vector>

namespace reincomp::stories {
struct Condition { int key,lo,hi; };
using Tests=std::vector<Condition>;
struct NativeBattle { int chapter=0,quest=0; std::string title; };
struct Action {
    Tests when;
    std::vector<std::pair<int,int>> assign,add;
    Formula guard;
    std::vector<std::pair<int,Formula>> calc;
    std::vector<int> run;
    int target=-1;
    bool suspend=false, finish=false;
    NativeBattle battle;
};
enum class Signal { Begin,Enter,Choice,QuestStart,Victory,Defeat,Retreat };
struct Event { Signal signal; int scene,target,quest,action; };
struct Timer { int ms; bool repeat; int action; };

struct Widget {
    enum Kind { Panel,Label,Image,Meter,Button } kind;
    int x,y,width,height;
    uint32_t color,background;
    int size,align;
    std::string text,image;
    int value,limit,action,bind;
    Tests when;
    bool hit(float px,float py) const { return px>=x && py>=y && px<x+width && py<y+height; }
};

struct Ground {
    float x=0,z=0;
    Ground operator+(Ground b) const { return {x+b.x,z+b.z}; }
    Ground operator-(Ground b) const { return {x-b.x,z-b.z}; }
    Ground operator*(float f) const { return {x*f,z*f}; }
    float length() const { return std::sqrt(x*x+z*z); }
};
struct Vertex {
    float x=0,y=0,z=0;
    Vertex operator+(Vertex b) const { return {x+b.x,y+b.y,z+b.z}; }
    Vertex operator-(Vertex b) const { return {x-b.x,y-b.y,z-b.z}; }
    Vertex operator*(float f) const { return {x*f,y*f,z*f}; }
};
struct Area {
    float x1,z1,x2,z2;
    bool contains(Ground p) const { return x1<p.x && p.x<x2 && z1<p.z && p.z<z2; }
    Ground clamp(Ground p) const { return {std::clamp(p.x,x1,x2),std::clamp(p.z,z1,z2)}; }
};
struct Part {
    enum Shape { Box,Cylinder,Cone,Orb,Mesh } shape;
    Vertex at,size,rotate;
    uint32_t color;
    bool lit;
    enum Motion { Still,Bob,Spin,Step,Swing } motion;
    float amount,rate;
    std::vector<Vertex> vertices;
    std::vector<std::array<int,3>> faces;
    struct Key { float phase; Vertex at,rotate; };
    int parent=-1;
    Vertex pivot;
    enum Cycle { Time, Distance, Idle } cycle=Time;
    std::vector<Key> frames;
    std::string texture;
    std::vector<Ground> uv;
};
struct Order {
    enum Move { Hold,Follow,Patrol,Flee } move;
    float distance,radius;
    int interval,action;
    Tests when;
};
struct Instance {
    std::string id;
    int model;
    Vertex at;
    float yaw,scale,speed,shadow;
    Tests when;
    std::vector<Ground> path;
    std::vector<Order> orders;
};
struct Shot {
    float yaw,pitch,span,ease;
    bool fixed;
    Ground target;
    Tests when;
};
struct Trigger { Ground at; float radius; std::string label; int action; Tests when; };

struct Level {
    Area bounds{};
    Ground spawn;
    int player=-1;
    float speed=0,shadow=0;
    uint32_t sky=0,fog=0;
    std::vector<Area> blockers;
    std::vector<Shot> cameras;
    std::vector<Instance> actors;
    std::vector<Trigger> triggers;
    explicit operator bool() const { return player>=0; }
    bool walkable(Ground p) const {
        if (!std::isfinite(p.x) || !std::isfinite(p.z) || p.x<bounds.x1 || p.x>bounds.x2 ||
            p.z<bounds.z1 || p.z>bounds.z2) return false;
        for (auto &b:blockers) if (b.contains(p)) return false;
        return true;
    }
};
struct Screen {
    std::string key;
    bool custom=false;
    std::vector<Timer> timers;
    std::vector<Widget> widgets;
    Level level;
};
struct Campaign {
    std::string id,cover;
    int revision=0,base=0,writable=0;
    int64_t since=0;
    std::vector<std::string> names;
    std::vector<int> defaults;
    std::vector<Action> actions;
    std::vector<Event> events;
    std::vector<std::vector<Part>> models;
    std::vector<Screen> screens;
    int scene(const std::string &name) const {
        for (int i=0;i<int(screens.size());++i) if (screens[i].key==name) return base+i;
        return -1;
    }
    bool owns(int i) const { return i>=base && i<base+int(screens.size()); }
    const Screen &screen(int i) const { return screens.at(i-base); }
};

template<class R>
Campaign readCampaign(R &r,int count,bool formulas=false,bool articulated=false) {
    Campaign c;
    c.id=r.id();
    c.cover=r.file();
    c.revision=r.word(65535,1);
    c.since=r.epoch();
    c.base=r.word(count-1);
    int length=r.word(count-c.base,1);
    auto scene=[&]() {
        int slot=r.word(c.base+length)-1;
        r.require(slot<0 || slot>=c.base);
        return slot;
    };
    std::set<std::string> unique;
    for (int group=0;group<2;++group) {
        for (int i=r.word(128-int(c.names.size()));i;--i) {
            auto key=r.id();
            r.require(unique.insert(key).second);
            c.names.push_back(key);
            c.defaults.push_back(r.integer());
        }
        if (!group) c.writable=int(c.names.size());
    }
    int variables=int(c.names.size());
    auto index=[&](int n){ r.require(n>0); return r.word(n-1); };
    auto tests=[&]() {
        Tests ts;
        for (int i=r.word(32);i;--i) {
            Condition test{index(variables),r.integer(),r.integer()};
            r.require(test.lo<=test.hi);
            ts.push_back(test);
        }
        return ts;
    };
    int actions=r.word(512), budget=32768;
    for (int i=0;i<actions;++i) {
        Action a;
        a.when=tests();
        std::array<bool,128> written{};
        auto destination=[&]() {
            int key=index(c.writable);
            r.require(!written[key]);
            written[key]=true;
            return key;
        };
        for (auto list:{&a.assign,&a.add})
            for (int j=r.word(c.writable);j;--j) list->push_back({destination(),r.integer()});
        if (formulas) {
            a.guard.read(r,variables,budget,true);
            for (int j=r.word(16);j;--j) {
                auto &term=a.calc.emplace_back();
                term.first=destination();
                term.second.read(r,variables,budget);
            }
            for (int j=r.word(16);j;--j) a.run.push_back(index(actions));
        }
        a.target=scene();
        a.suspend=r.word(1);
        a.finish=r.word(1);
        if (r.word(1)) a.battle={r.word(2147483647,1),r.word(2147483647,1),r.text()};
        r.require(!a.finish || !a.battle.quest);
        r.require(!a.finish || (a.target<0 && !a.suspend));
        c.actions.push_back(std::move(a));
    }
    for (auto &action:c.actions) for (auto index:action.run) {
        auto &call=c.actions[index];
        r.require(call.run.empty() && call.target<0 && !call.suspend && !call.finish && !call.battle.quest);
    }
    for (int i=r.word(256);i;--i) {
        Event e{Signal(r.word(6)),scene(),scene(),r.word(2147483647),index(actions)};
        auto &a=c.actions[e.action];
        r.require(!a.battle.quest || e.signal==Signal::Choice);
        r.require(e.signal!=Signal::Enter || (a.target<0 && !a.suspend && !a.finish));
        c.events.push_back(e);
    }
    auto ground=[&]() { return Ground{r.real(),r.real()}; };
    auto vertex=[&]() { return Vertex{r.real(),r.real(),r.real()}; };
    auto box=[&]() {
        Area a{r.real(),r.real(),r.real(),r.real()};
        r.require(a.x1<a.x2 && a.z1<a.z2);
        return a;
    };
    std::set<std::string> textures;
    int models=r.word(256);
    std::vector<int> cost;
    for (int i=0;i<models;++i) {
        auto &model=c.models.emplace_back();
        int triangles=0;
        for (int n=r.word(256,1);n;--n) {
            auto &part=model.emplace_back();
            part.shape=Part::Shape(r.word(4));
            part.at=vertex();
            part.size={r.real(.001f,2000),r.real(.001f,2000),r.real(.001f,2000)};
            part.rotate=vertex();
            part.color=r.color();
            part.lit=r.word(1);
            part.motion=Part::Motion(r.word(4));
            part.amount=r.real(-360,360);
            part.rate=r.real(-10,10);
            int vertices=r.word(8192);
            for (int v=0;v<vertices;++v) part.vertices.push_back(vertex());
            int faces=r.word(12000);
            if (part.shape==Part::Mesh) r.require(vertices>=3 && faces && vertices<=3*faces);
            else r.require(vertices==0 && faces==0);
            for (int f=0;f<faces;++f) {
                auto &tri=part.faces.emplace_back(std::array<int,3>{index(vertices),index(vertices),index(vertices)});
                r.require(tri[0]!=tri[1] && tri[1]!=tri[2] && tri[0]!=tri[2]);
            }
            if (articulated) {
                part.parent=r.word(int(model.size())-1)-1;
                part.pivot=vertex();
                part.cycle=Part::Cycle(r.word(2));
                int frames=r.word(64);
                r.require((!frames && part.cycle==Part::Time) || (frames>=2 && part.rate!=0));
                for (int i=0;i<frames;++i) {
                    float phase=r.real(0,.99999f);
                    r.require(i ? phase>part.frames.back().phase : phase==0);
                    part.frames.push_back({phase,vertex(),vertex()});
                }
                part.texture=r.file({".png"});
                if (!part.texture.empty()) {
                    textures.insert(part.texture);
                    r.require(part.shape==Part::Mesh && textures.size()<=32);
                    for (int i=0;i<vertices;++i)
                        part.uv.push_back({r.real(-64,64),r.real(-64,64)});
                }
            }
            constexpr int sizes[]={12,48,24,120,0};
            triangles+=sizes[part.shape]+faces;
        }
        cost.push_back(triangles);
    }
    unique.clear();
    for (int i=0;i<length;++i) {
        auto &s=c.screens.emplace_back();
        s.key=r.id();
        r.require(unique.insert(s.key).second);
        s.custom=r.word(1);
        for (int j=r.word(32);j;--j) {
            Timer t{r.word(3600000,100),bool(r.word(1)),index(actions)};
            r.require(!c.actions[t.action].battle.quest);
            r.require(t.ms>=500 || c.actions[t.action].target<0);
            s.timers.push_back(t);
        }
        int used=0;
        for (int j=r.word(64);j;--j) {
            auto &w=s.widgets.emplace_back();
            w.kind=Widget::Kind(r.word(4));
            w.x=r.word(1279); w.y=r.word(719);
            w.width=r.word(1280-w.x,1); w.height=r.word(720-w.y,1);
            w.color=r.color(); w.background=r.color();
            w.size=r.word(120,10); w.align=r.word(2);
            w.text=r.text(); w.image=r.file();
            w.value=r.word(variables)-1;
            w.limit=r.word(1000000,1);
            w.action=r.word(actions)-1;
            w.bind=r.word(9);
            w.when=tests();
            r.require((w.value>=0)==(w.kind==Widget::Meter) &&
                      (w.action>=0)==(w.kind==Widget::Button) &&
                      (!w.image.empty())==(w.kind==Widget::Image));
            if (w.bind) {
                r.require(w.action>=0 && !(used&(1<<w.bind)));
                used|=1<<w.bind;
            }
        }
        if (!r.word(1)) continue;
        auto &l=s.level;
        r.require(!s.custom);
        l.bounds=box(); l.spawn=ground();
        l.player=index(models);
        int triangles=cost[l.player];
        r.require(triangles<=60000);
        l.speed=r.real(.1f,30); l.shadow=r.real(0,10);
        l.sky=r.color(); l.fog=r.color();
        for (int j=r.word(128);j;--j) l.blockers.push_back(box());
        r.require(l.walkable(l.spawn));
        for (int j=r.word(16,1);j;--j) {
            auto &v=l.cameras.emplace_back();
            v.yaw=r.real(-360,360); v.pitch=r.real(10,90); v.span=r.real(2,200); v.ease=r.real(0,30);
            v.fixed=r.word(1);
            if (v.fixed) v.target=ground();
            v.when=tests();
        }
        r.require(l.cameras.back().when.empty());
        std::set<std::string> actorIds;
        for (int j=r.word(512);j;--j) {
            auto &a=l.actors.emplace_back();
            a.id=r.text();
            r.require(a.id.empty() || (r.validId(a.id) && actorIds.insert(a.id).second));
            a.model=index(models);
            triangles+=cost[a.model];
            r.require(triangles<=60000);
            a.at=vertex(); a.yaw=r.real(-360,360); a.scale=r.real(.01f,100);
            a.speed=r.real(.1f,30); a.shadow=r.real(0,10);
            a.when=tests();
            for (int k=r.word(64);k;--k) {
                a.path.push_back(ground());
                r.require(l.walkable(a.path.back()));
            }
            for (int k=r.word(16);k;--k) {
                auto &o=a.orders.emplace_back();
                o.move=Order::Move(r.word(3));
                r.require(o.move!=Order::Patrol || !a.path.empty());
                o.distance=r.real(0,2000); o.radius=r.real(.05f,2000);
                o.interval=r.word(3600000,100);
                o.action=r.word(actions)-1;
                r.require(o.action<0 || !c.actions[o.action].battle.quest);
                o.when=tests();
            }
        }
        for (int j=r.word(128);j;--j) {
            l.triggers.push_back({ground(),r.real(.05f,100),r.text(),index(actions),tests()});
            auto &t=l.triggers.back();
            r.require(!t.label.empty() || !c.actions[t.action].battle.quest);
        }
    }
    return c;
}
} // namespace reincomp::stories
